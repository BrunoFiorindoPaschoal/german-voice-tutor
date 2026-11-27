-- Fase 4, bloco 8 — registro de eixos (§7.5) e a camada de views.
--
-- ---------------------------------------------------------------------------
-- O problema, dito com o número que já existe
-- ---------------------------------------------------------------------------
-- Hoje há **um** eixo com denominador congelado e série monotônica: a coorte,
-- 1 678, `vivos` = 13. Se gramática, quota de fala e memória entrarem sem
-- declaração, o dashboard plota curvas incomparáveis lado a lado e ninguém
-- sabe qual delas mente. Pior: `vivos` sobe **por construção** (C-15,
-- append-only) e um gráfico ascendente parece aprendizado.
--
-- O registro existe para que "qual é o denominador disto?" tenha resposta em
-- SQL, e não na cabeça de quem plota. Ele é a tabela; `v_eixos` é a view que a
-- metade 2 lê (C-F4-1).
--
-- ---------------------------------------------------------------------------
-- Os seis números que só saem com legenda (C-F4-3)
-- ---------------------------------------------------------------------------
-- São os da §2 do handoff, e estão marcados `legenda_obrigatoria = 1`. A CHECK
-- abaixo torna impossível registrar um deles com legenda vazia ou curta — não
-- por gosto de constraint, mas porque a legenda que não existe no banco vira a
-- legenda que ninguém escreve na tela.

PRAGMA foreign_keys = ON;

CREATE TABLE metric_axes (
    axis        TEXT PRIMARY KEY,
    -- A view que serve o eixo. C-F4-1: a UI lê daqui, nunca da tabela crua.
    view_name   TEXT NOT NULL,
    -- Em palavras, não em número: "1 678 lemas da coorte 2026-08-04" diz o que
    -- "1678" não diz, e é o que impede somar eixos de denominadores diferentes.
    denominador TEXT NOT NULL CHECK (length(denominador) >= 10),
    denominador_congelado INTEGER NOT NULL CHECK (denominador_congelado IN (0, 1)),
    monotonico  INTEGER NOT NULL CHECK (monotonico IN (0, 1)),
    legenda_obrigatoria INTEGER NOT NULL DEFAULT 0
        CHECK (legenda_obrigatoria IN (0, 1)),
    legenda     TEXT,
    fonte       TEXT NOT NULL,

    -- C-F4-2/C-F4-3 como constraint: número da lista dos seis sem legenda de
    -- verdade não entra. 40 caracteres não é um limite estético — é o piso
    -- abaixo do qual a legenda repete o nome do eixo e não diz nada.
    CHECK (legenda_obrigatoria = 0
           OR (legenda IS NOT NULL AND length(legenda) >= 40)),
    -- Série monotônica sem denominador congelado é a combinação que engana
    -- mais: o numerador só sobe e o denominador se move debaixo dele.
    CHECK (monotonico = 0 OR denominador_congelado = 1)
);

INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES

-- ---------------------------------------------------------------- os seis
('vivos', 'v_eixo_vivos',
 '1 678 lemas da coorte congelada 2026-08-04 (1 681 - 3 exclusoes)', 1, 1, 1,
 'Sobe e NUNCA desce, por construcao: `produced` e append-only (C-15), reavaliar acrescenta e jamais remove. Uma curva ascendente aqui NAO e evidencia de aprendizado — e o que a definicao garante. O trade-off esta declarado na migration 0012: reavaliar a sessao 6 com o mesmo audio derrubou vivos de 6 para 5, e foi por isso que a metrica virou monotonica.',
 'coorte 2026-08-04'),

('mean_inter_turn_silence_ms', 'v_eixo_fluencia',
 'turnos com silencio medido por sessao (varia por sessao)', 0, 0, 1,
 'NAO e hesitacao. E o silencio ENTRE turnos, e carrega dentro dele a latencia do modelo — que tem mediana de 1 242 a 3 047 ms conforme a rodada. Nao se soma nem se compara com `filler_ratio`, que e intra-turno. Hesitacao intra-turno mora em `hesitation_metrics`, e sao coisas diferentes.',
 'fluency_metrics'),

('hesitation_por_minuto', 'v_eixo_hesitacao',
 'minutos de fala do Bruno na sessao (varia por sessao)', 0, 0, 1,
 'Sem teto e sem piso calibrado. Eu declarei um teto de hesitacao que nao existe (falha silenciosa n. 5 da Fase 3) — nao existe numero publicado que diga quantas pausas por minuto e "normal" para B2 em conversa espontanea. Serve para comparar o Bruno com o Bruno, nunca com uma referencia.',
 'hesitation_metrics'),

('latencia_por_etapa', 'v_eixo_latencia',
 'ciclos voz-a-voz da rodada (10 na run 1)', 0, 0, 1,
 'A soma das medianas por etapa NAO e a mediana do total — cada etapa tem seu proprio p50 e eles nao caem no mesmo ciclo. E ha uma parcela NAO MEDIDA: o buffer do dispositivo ate o endpoint (~22 ms em MME, ~6 ms em WASAPI estereo) so entrou no orcamento depois. `rede_e_modelo` e 94 % do total e nao tem fronteira exposta pela Live API.',
 'latency_marks'),

('rejeitados_pelo_gate', 'v_eixo_gate',
 'candidatos a card enfileirados na sessao', 0, 0, 1,
 'NAO e "alucinacoes eliminadas". O gate de pal/s tem precisao 100 % e 0 falsos positivos, mas recall amplo de 44 %: MAIS DA METADE da contaminacao passa. E piso, nao garantia, e quem protege a colecao continua sendo o C-3 com aprovacao humana por batch.',
 'anki_write_queue'),

('rede_e_modelo', 'v_eixo_rede_modelo',
 'ciclos voz-a-voz da rodada, por rodada separadamente', 0, 0, 1,
 'PROIBIDO virar linha de tendencia. Varia 3,7x DENTRO da run 2 (1 441 a 5 402 ms na mesma sessao) e a variancia nao esta caracterizada — N rodadas na mesma configuracao nao foram autorizadas (secao 2 do prompt da Fase 4). Distribuicao ou nada. Duas rodadas nao separam carga de rede de efeito de configuracao.',
 'latency_marks'),

-- --------------------------------------------------- os eixos desta fase
('memoria_precisao', 'v_memoria_precisao',
 'fatos com veredito humano registrado (hoje: 0)', 0, 0, 0, NULL, 'F4.4'),
('memoria_promocao', 'v_memoria_promocao',
 'fatos provisorios elegiveis a promocao (hoje: 0)', 0, 0, 0, NULL, 'F4.4'),
('gramatica_cobertura', 'v_gramatica_cobertura',
 '17 categorias da taxonomia do paragrafo 7 (fechada)', 1, 1, 0, NULL, 'F4.5'),
('gramatica_calibracao', 'v_gramatica_calibracao',
 'blocos com autoavaliacao E veredito preenchidos (hoje: 0)', 0, 0, 0, NULL, 'F4.5'),
('quota_de_fala', 'v_quota_fala',
 'palavras do bloco somando os dois falantes, nunca tempo', 0, 0, 0, NULL, 'F4.6');

-- ------------------------------------------------------------------ v_eixos
-- O registro visto pela UI. C-F4-1: nada na metade 2 le `metric_axes` direto.
CREATE VIEW v_eixos AS
SELECT axis, view_name, denominador, denominador_congelado, monotonico,
       legenda_obrigatoria, legenda, fonte,
       CASE WHEN monotonico = 1
            THEN 'Sobe e nunca desce POR CONSTRUCAO. Ascensao nao e evidencia.'
            ELSE 'Nao monotonico: pode subir e descer, e descer nao e regressao.'
       END AS nota_monotonicidade
  FROM metric_axes;

-- ------------------------------------------------ as views dos seis números
-- Nascem aqui porque C-F4-1 vale a partir de agora: se a metade 2 tivesse de
-- ler `latency_marks` ou `cohort_members` direto, o contrato estaria quebrado
-- no dia em que a primeira tela for escrita.

CREATE VIEW v_eixo_vivos AS
SELECT c.name AS coorte,
       (SELECT count(*) FROM cohort_members m
         WHERE m.cohort_id = c.id AND m.excluded_reason IS NULL) AS denominador,
       (SELECT count(DISTINCT e.note_id) FROM production_events e
         JOIN cohort_members m2 ON m2.note_id = e.note_id AND m2.cohort_id = c.id
        WHERE e.event_type = 'produced' AND m2.excluded_reason IS NULL) AS vivos,
       1 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'vivos') AS legenda
  FROM cohorts c;

CREATE VIEW v_eixo_fluencia AS
SELECT session_id, mean_inter_turn_silence_ms, inter_turn_silence_count,
       filler_ratio, words_per_minute, computed_from,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'mean_inter_turn_silence_ms')
           AS legenda
  FROM fluency_metrics;

CREATE VIEW v_eixo_hesitacao AS
SELECT session_id, n_pausas, mediana_ms, p90_ms, fala_total_ms,
       por_minuto_de_fala, config,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'hesitation_por_minuto')
           AS legenda
  FROM hesitation_metrics;

CREATE VIEW v_eixo_latencia AS
SELECT m.run_id, m.stage, count(*) AS n_ciclos,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'latencia_por_etapa')
           AS legenda
  FROM latency_marks m GROUP BY m.run_id, m.stage;

CREATE VIEW v_eixo_rede_modelo AS
SELECT run_id, cycle_idx, t_ms,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'rede_e_modelo') AS legenda
  FROM latency_marks WHERE stage = 'rede_e_modelo';

CREATE VIEW v_eixo_gate AS
SELECT session_id,
       count(*) AS denominador,
       sum(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) AS rejeitados,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'rejeitados_pelo_gate')
           AS legenda
  FROM anki_write_queue GROUP BY session_id;
