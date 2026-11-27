-- Fase 4, bloco 9 — a camada de leitura (C-F4-1).
--
-- ---------------------------------------------------------------------------
-- Antes de qualquer view nova: duas do bloco 8 estavam ERRADAS
-- ---------------------------------------------------------------------------
-- `v_eixo_rede_modelo` filtrava `WHERE stage = 'rede_e_modelo'`. Não existe
-- marca com esse nome. `latency_marks.stage` guarda os TAPS crus
-- (`vad_user_stopped`, `server_first_audio`, `device_first_audio`, ...) e
-- `rede_e_modelo` é um DELTA entre dois deles, derivado em
-- `tutor/session/latency.py` (`ETAPAS`) e nunca gravado — a migration 0014 diz
-- isso com todas as letras: "deltas nunca são gravados".
--
-- Consequência medida: contra o banco real a view devolvia **zero linhas**, sem
-- erro nenhum. Os testes do bloco 8 passaram porque verificavam os NOMES das
-- colunas, nunca que saísse uma linha. É o placar de falha silenciosa nº 11, e
-- é meu: "a view existe e tem teste" não é evidência de que ela devolve dado.
--
-- `v_eixo_latencia` errava de outro jeito, menos visível: agrupava por `stage`
-- cru e devolvia `n_ciclos` por TAP. Ninguém plotando isso veria latência
-- nenhuma — veria quantas vezes cada carimbo foi feito, com os nomes das
-- etapas do orçamento (`rede_e_modelo`, `fila_de_saida`) ausentes da saída.
--
-- As duas são refeitas aqui, calculando os deltas em SQL. E como agora existem
-- DUAS implementações da mesma conta (a de `latency.py` e a daqui), há teste
-- que compara as duas ciclo a ciclo sobre as três rodadas reais: divergir
-- derruba a suíte.
--
-- ---------------------------------------------------------------------------
-- A parcela NÃO MEDIDA entra como LINHA, não como nota de rodapé
-- ---------------------------------------------------------------------------
-- O buffer do dispositivo até o endpoint (~22 ms em MME, ~6 ms em WASAPI
-- estéreo) não está instrumentado. Ele aparece em `v_eixo_latencia` como uma
-- linha de verdade, com `t_ms NULL` e `medido = 0`. Assim qualquer renderizador
-- ingênuo — inclusive um que só faça `for linha in view` — mostra a parcela
-- nomeada. Deixá-la fora da view e confiar que a UI lembre de escrever a
-- ressalva é a maneira conhecida de a ressalva não ser escrita.
--
-- ---------------------------------------------------------------------------
-- `v_eixo_vivos` vira SÉRIE, e continua sendo UM eixo
-- ---------------------------------------------------------------------------
-- A §11 do spec pede "curva de vocabulário morto ao longo do tempo". A curva e
-- o valor de hoje são o MESMO número; registrá-los como dois eixos daria dois
-- denominadores para uma coisa só e furaria `test_os_seis_numeros`. Então a
-- view devolve uma linha por dia, acumulada, e o valor corrente é a última.
--
-- A linha de dia zero (`frozen_at` da coorte, `vivos = 0`) existe para que a
-- curva tenha origem e para que o denominador continue legível quando ainda
-- não há nenhum `produced` — banco novo devolvendo zero linhas seria um
-- gráfico vazio indistinguível de um gráfico quebrado.
--
-- ---------------------------------------------------------------------------
-- `v_quota_fala` deixa de ser só legenda e passa a ser o dado
-- ---------------------------------------------------------------------------
-- No bloco 6 ela guardava o piso e a legenda; a conta morava em `quota.py`. A
-- UI lendo views obrigaria a UI a chamar `quota.py`, que lê tabela. Agora a
-- conta está aqui e é `quota.por_bloco()` que lê a view — uma implementação
-- só, na direção certa. A contagem de palavras usa a função `n_palavras`
-- registrada em `db.connect()`, que É o `str.split()` do Python: a alternativa
-- (contar espaços em SQL) seria uma segunda definição de "palavra".
--
-- O bloco sintético `livre` para sessão sem `session_blocks` continua existindo
-- — é ele que faz o CONTROLE do experimento do bloco 6 sair pelo mesmo código
-- que o tratamento.

PRAGMA foreign_keys = ON;

-- ============================================================ latência
DROP VIEW v_eixo_rede_modelo;
DROP VIEW v_eixo_latencia;

-- Pivô: uma linha por ciclo, cada tap em sua coluna. Um ciclo sem os dois taps
-- de uma etapa não contribui para AQUELA etapa e continua contribuindo para as
-- outras — o mesmo comportamento de `latency.distribuicoes()`, e é por isso que
-- cada etapa tem o seu próprio n.
CREATE VIEW v_eixo_latencia AS
WITH ciclo AS (
    SELECT run_id, cycle_idx,
           max(CASE WHEN stage = 'vad_user_stopped'         THEN t_ms END) AS vad_stop,
           max(CASE WHEN stage = 'vad_user_stopped_decided' THEN t_ms END) AS vad_dec,
           max(CASE WHEN stage = 'server_first_audio'       THEN t_ms END) AS srv_audio,
           max(CASE WHEN stage = 'server_first_text'        THEN t_ms END) AS srv_text,
           max(CASE WHEN stage = 'device_first_audio'       THEN t_ms END) AS dev_audio,
           max(CASE WHEN stage = 'bot_stopped'              THEN t_ms END) AS bot_stop
      FROM latency_marks
     GROUP BY run_id, cycle_idx
),
etapa AS (
    SELECT run_id, cycle_idx, 'piso_do_observador' AS etapa,
           vad_dec - vad_stop AS t_ms, 1 AS medido, 0 AS no_orcamento, 1 AS ordem
      FROM ciclo WHERE vad_dec IS NOT NULL AND vad_stop IS NOT NULL
    UNION ALL
    SELECT run_id, cycle_idx, 'rede_e_modelo',
           srv_audio - vad_stop, 1, 1, 2
      FROM ciclo WHERE srv_audio IS NOT NULL AND vad_stop IS NOT NULL
    UNION ALL
    SELECT run_id, cycle_idx, 'fila_de_saida',
           dev_audio - srv_audio, 1, 1, 3
      FROM ciclo WHERE dev_audio IS NOT NULL AND srv_audio IS NOT NULL
    UNION ALL
    -- A parcela que não está instrumentada. Uma linha, nomeada, com t_ms NULL.
    SELECT r.id, NULL, 'buffer_do_dispositivo_NAO_MEDIDO',
           NULL, 0, 1, 4
      FROM latency_runs r
    UNION ALL
    SELECT run_id, cycle_idx, 'total_ate_o_dispositivo',
           dev_audio - vad_stop, 1, 0, 5
      FROM ciclo WHERE dev_audio IS NOT NULL AND vad_stop IS NOT NULL
    UNION ALL
    SELECT run_id, cycle_idx, 'texto_apos_audio',
           srv_text - srv_audio, 1, 0, 6
      FROM ciclo WHERE srv_text IS NOT NULL AND srv_audio IS NOT NULL
    UNION ALL
    SELECT run_id, cycle_idx, 'duracao_da_fala_da_tutora',
           bot_stop - srv_audio, 1, 0, 7
      FROM ciclo WHERE bot_stop IS NOT NULL AND srv_audio IS NOT NULL
)
SELECT e.run_id, e.cycle_idx, e.etapa, e.t_ms, e.medido, e.no_orcamento, e.ordem,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'latencia_por_etapa')
           AS legenda
  FROM etapa e;

-- Ciclo a ciclo, de propósito. Uma view que já entregasse mediana convidaria a
-- ligar os pontos, e ligar os pontos é o que a §2 do prompt proibiu.
CREATE VIEW v_eixo_rede_modelo AS
SELECT run_id, cycle_idx, t_ms,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'rede_e_modelo') AS legenda
  FROM v_eixo_latencia
 WHERE etapa = 'rede_e_modelo';

-- ============================================================ vivos, em série
DROP VIEW v_eixo_vivos;

CREATE VIEW v_eixo_vivos AS
WITH denom AS (
    SELECT c.id, c.name, c.frozen_at,
           (SELECT count(*) FROM cohort_members m
             WHERE m.cohort_id = c.id AND m.excluded_reason IS NULL) AS denominador
      FROM cohorts c
),
-- Primeira produção de cada lema. `produced` é append-only (C-15): reavaliar
-- acrescenta eventos, e contar a PRIMEIRA data de cada note é o que impede que
-- uma reavaliação mova um ponto que já está na curva.
primeira AS (
    SELECT m.cohort_id, e.note_id, min(date(e.occurred_at)) AS dia
      FROM production_events e
      JOIN cohort_members m ON m.note_id = e.note_id
     WHERE e.event_type = 'produced' AND m.excluded_reason IS NULL
     GROUP BY m.cohort_id, e.note_id
),
por_dia AS (
    SELECT cohort_id, dia, count(*) AS novos FROM primeira GROUP BY cohort_id, dia
),
serie AS (
    SELECT d.name AS coorte, date(d.frozen_at) AS data, 0 AS vivos,
           d.denominador, 0 AS n_novos
      FROM denom d
    UNION ALL
    SELECT d.name, p.dia,
           sum(p.novos) OVER (PARTITION BY p.cohort_id ORDER BY p.dia),
           d.denominador, p.novos
      FROM por_dia p JOIN denom d ON d.id = p.cohort_id
)
SELECT coorte, data, vivos, denominador, n_novos,
       1 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'vivos') AS legenda
  FROM serie;

-- ============================================================ quota de fala
DROP VIEW v_quota_fala;

CREATE VIEW v_quota_fala AS
WITH bloco AS (
    SELECT session_id, kind, category, t_start_ms, t_end_ms FROM session_blocks
    UNION ALL
    -- O formato livre é um bloco só. É isto que faz o controle do experimento
    -- sair pelo mesmo caminho que o tratamento, sem código separado — e código
    -- separado para o controle seria a maneira mais fácil de medir duas coisas
    -- diferentes e chamá-las de comparação.
    SELECT s.id, 'livre', NULL, 0, NULL FROM sessions s
     WHERE NOT EXISTS (SELECT 1 FROM session_blocks b WHERE b.session_id = s.id)
),
somado AS (
    SELECT b.session_id, b.kind, b.category, b.t_start_ms, b.t_end_ms,
           coalesce(sum(CASE WHEN t.speaker = 'user'
                             THEN n_palavras(t.text_live) END), 0) AS palavras_bruno,
           coalesce(sum(CASE WHEN t.speaker = 'tutor'
                             THEN n_palavras(t.text_live) END), 0) AS palavras_tutora
      FROM bloco b
      LEFT JOIN session_turns t
             ON t.session_id = b.session_id
            -- Turno sem `started_ms` cai no PRIMEIRO bloco. É o que acontece
            -- com os turnos de usuário das sessões antigas; no formato livre há
            -- um bloco só e não muda nada, no de dois blocos importaria — por
            -- isso a regra está escrita e não implícita.
            AND ((t.started_ms IS NULL
                  AND b.t_start_ms = (SELECT min(b2.t_start_ms) FROM bloco b2
                                       WHERE b2.session_id = b.session_id))
                 OR (t.started_ms IS NOT NULL
                     AND t.started_ms >= b.t_start_ms
                     AND (b.t_end_ms IS NULL OR t.started_ms <= b.t_end_ms)))
     GROUP BY b.session_id, b.kind, b.category, b.t_start_ms, b.t_end_ms
)
SELECT session_id, kind, category, t_start_ms, t_end_ms,
       palavras_bruno, palavras_tutora,
       palavras_bruno + palavras_tutora AS total,
       -- Zero palavras NÃO é 0 %: é ausência de denominador. A diferença é a
       -- mesma que separa a taxa de promoção de fato (0/0) de um fracasso.
       CASE WHEN palavras_bruno + palavras_tutora > 0
            THEN 100.0 * palavras_bruno / (palavras_bruno + palavras_tutora)
       END AS pct,
       60 AS piso_pct,
       0  AS monotonico,
       -- A legenda passa a viver no REGISTRO e a view a copia, como as outras.
       -- Antes ela era literal aqui dentro; com a view devolvendo uma linha por
       -- bloco, banco sem sessão nenhuma devolveria zero linhas e a legenda
       -- sumiria junto com o dado. A legenda é da métrica, não da linha.
       (SELECT legenda FROM metric_axes WHERE axis = 'quota_de_fala') AS legenda
  FROM somado;

UPDATE metric_axes SET
    legenda = 'Quota de fala do Bruno = palavras dele / palavras totais do bloco. Denominador = palavras do bloco (dele + da tutora), nunca o tempo. Abaixo de 60 % é FALHA DO BLOCO, NÃO DO ALUNO: o bloco foi desenhado para que ele fale, e se ele não falou é o desenho que não elicitou. Contado sobre session_turns.text_live nos dois falantes; o lado do usuário pode subcontar quando há barge-in, então a quota medida é piso do piso. Controle do formato livre (sessões 6-8): 33,5 %, 22,8 %, 28,8 % — as três reprovam.'
 WHERE axis = 'quota_de_fala';

-- ============================================================ erros
-- Eixo novo. O mapa de calor da §11 do spec.
CREATE VIEW v_eixo_erros AS
SELECT s.id AS session_id, s.started_at, s.status,
       t.category,
       count(e.id) AS n,
       coalesce(sum(CASE WHEN e.confidence_tier = 'alta' THEN 1 ELSE 0 END), 0)
           AS n_alta,
       coalesce(sum(CASE WHEN e.engines_agree = 1 THEN 1 ELSE 0 END), 0)
           AS n_concordam,
       -- Zero numa sessão NÃO avaliada não é "não errou": é "ninguém julgou".
       -- A coluna existe para que a UI possa dizer as duas coisas com palavras
       -- diferentes, que é o mesmo motivo do gatilho de veredito do bloco 5.
       CASE WHEN s.status = 'evaluated' THEN 1 ELSE 0 END AS julgada,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'erros_por_categoria')
           AS legenda
  FROM sessions s
  CROSS JOIN grammar_topics t
  LEFT JOIN error_events e
         ON e.session_id = s.id AND e.category = t.category
 GROUP BY s.id, t.category;

INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES
('erros_por_categoria', 'v_eixo_erros',
 'error_events da sessao, que so existem se a sessao foi avaliada', 0, 0, 0,
 'Zero erros numa sessao com status <> evaluated significa AVALIADOR NAO RODOU, nunca "nao errou" — a coluna `julgada` separa os dois casos. E o numero por sessao nao compara: a sessao 6 tem 729 s e a 8 tem 515 s, entao contagem bruta mede tambem quanto tempo se falou.',
 'F4.9');

-- ============================================================ listagens
-- As quatro abaixo NÃO são eixos: cada linha é uma entidade (uma sessão, um
-- alvo, um fato, um tópico), não uma medida com denominador. Estão declaradas
-- como exceção em `tests/test_ui_read.py`, com a razão escrita ao lado.

CREATE VIEW v_sessoes AS
SELECT s.id, s.started_at, s.duration_s, s.status, s.formato, s.topic,
       s.backend, s.backend_model, s.evaluated_at, s.exit_criterion, s.exit_met,
       (SELECT count(*) FROM session_turns t
         WHERE t.session_id = s.id AND t.speaker = 'user')  AS n_turnos_bruno,
       (SELECT count(*) FROM session_turns t
         WHERE t.session_id = s.id AND t.speaker = 'tutor') AS n_turnos_tutora,
       (SELECT count(*) FROM error_events e WHERE e.session_id = s.id) AS n_erros,
       (SELECT count(*) FROM session_blocks b WHERE b.session_id = s.id) AS n_blocos
  FROM sessions s;

-- `lemma` é ALEMÃO. C-F4-4: quem lê esta view decide se revela; o default da
-- camada de leitura é não revelar. A coluna existe separada de tudo o mais
-- justamente para que esconder seja uma linha de código e não uma auditoria.
CREATE VIEW v_agenda AS
SELECT t.session_id, t.position, t.source_list, t.modo, t.elicitable,
       t.elicited, t.produced, t.stability_at_plan, t.note_id,
       t.lemma_at_plan AS lemma_de
  FROM session_targets t;

-- `fact_de` é ALEMÃO. Mesma regra.
CREATE VIEW v_memoria AS
SELECT f.id, f.dominio, f.status, f.first_seen, f.first_session_id,
       f.last_confirmed, f.n_confirmacoes,
       f.fact_de,
       (SELECT count(*) FROM bruno_fact_events e WHERE e.fact_id = f.id) AS n_eventos
  FROM bruno_facts f;

CREATE VIEW v_gramatica_topicos AS
SELECT t.category, t.last_taught_at, t.last_taught_session, t.last_outcome,
       t.n_taught,
       (SELECT count(*) FROM error_events e WHERE e.category = t.category) AS n_erros,
       (SELECT count(*) FROM grammar_blocks b WHERE b.category = t.category) AS n_blocos
  FROM grammar_topics t;
