-- Fase 5, bloco 4 — a partição A × B é dura no banco e macia no prompt.
--
-- ===========================================================================
-- 4.1 — o detector de eco erra, e errou ANTES
-- ===========================================================================
-- `echo.ocorre` casava por token exato ou prefixo de 5 com contenção mútua.
-- `beabsichtigst` e `beabsichtigen` compartilham `beabs` e nenhum é prefixo do
-- outro: **falso negativo**, declarado no módulo desde a Fase 2 e disparado na
-- sessão 9, no turno 16, na mesma frase que continha o outro lema de B.
--
-- O falso negativo não é o problema. O problema é que **a dívida 7 da Fase 2
-- foi declarada fechada com «0 de 5 → 0 de 5» produzido por este detector.**
--
-- O v2 remove UMA terminação flexional declarada de cada lado e compara
-- radicais. `echo_detector` carimba qual régua escreveu cada linha, porque o
-- número mudou e um número que muda sem dizer com que régua foi medido reabre
-- uma dívida sem ninguém perceber.
--
-- ===========================================================================
-- 4.2 — a violação de A não tinha eixo, e teve 3 de 8
-- ===========================================================================
-- `verbissen` (turno 19), `Abreisedatum` (27), `Verwirrung` (34) — três lemas
-- do conjunto A ditos pela tutora, onde ela **nunca** deveria dizer. Nenhum
-- virou `produced`, então a métrica-mestre não foi inflada — **mas isso é
-- sorte**, e `tutor_said_lemma` nunca foi lido com o sinal invertido para A.
--
-- É a mesma coluna, lida ao contrário. Para B, `tutor_said_lemma = 1` é o
-- comportamento desejado; para A, é violação da partição.
--
-- **NÃO é falha dura da sessão**, e a decisão está no enunciado: o modelo não
-- se controla, e uma sessão abortada por isso perde todo o resto. Mostra,
-- conta, alerta.
--
-- ===========================================================================
-- 4.3 — o conjunto B não fez o trabalho
-- ===========================================================================
-- Os dois lemas de B da sessão 9 apareceram **uma vez cada, na mesma frase, no
-- turno 16 de 37, aos 130 s de 686** — os primeiros 19 % da aula. E o teste da
-- §7.1 (entender ser necessário para a conversa seguir) **falha** no
-- transcript: a resposta do Bruno no turno 17 responde ao tema, não aos verbos.
--
-- `tutor_n_mencoes` e `v_conjunto_b` respondem as duas primeiras perguntas:
-- menções por lema e distribuição ao longo da sessão. A terceira — «houve
-- turno do Bruno que DEPENDESSE do lema?» — **não é automatizável, e isto é a
-- declaração exigida pelo enunciado**: decidir se uma resposta dependeu de uma
-- palavra é juízo sobre o conteúdo do turno, do mesmo tipo que o §10 mediu
-- custar uma ordem de grandeza quando se pede ao modelo sem o verbatim antes.
-- Nenhum proxy foi fabricado. A coluna não existe.
--
-- n = 2 lemas, uma sessão. Toda conclusão daqui carrega isso.

PRAGMA foreign_keys = ON;

-- Quantas vezes, e não só se. NULL = medido antes da 0030.
ALTER TABLE production_events ADD COLUMN tutor_n_mencoes INTEGER;

-- Qual régua. NULL = as linhas escritas antes desta migration, todas v1.
ALTER TABLE production_events ADD COLUMN echo_detector TEXT
    CHECK (echo_detector IS NULL OR echo_detector IN ('v1', 'v2'));

-- ============================================================ violação de A
-- `FROM sessions`, e não `FROM session_targets`: uma sessão sem nenhum alvo de
-- A ainda precisa de linha, com denominador 0 e `pct` NULL. Agrupar pelos
-- alvos faria a sessão SUMIR da view — e sumir é indistinguível de «não tem
-- violação», que é a leitura oposta.
CREATE VIEW v_violacao_de_a AS
SELECT s.id AS session_id,
       count(t.id) AS denominador,
       coalesce(sum(CASE WHEN e.tutor_said_lemma = 1 THEN 1 ELSE 0 END), 0)
           AS n_violacoes,
       -- Zero alvos de A não é 0 % de violação: é ausência de denominador.
       CASE WHEN count(t.id) > 0
            THEN 100.0 * sum(CASE WHEN e.tutor_said_lemma = 1 THEN 1 ELSE 0 END)
                 / count(t.id)
       END AS pct,
       max(e.echo_detector) AS detector,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'violacao_de_a') AS legenda
  FROM sessions s
  LEFT JOIN session_targets t
         ON t.session_id = s.id AND t.modo = 'produktion'
  LEFT JOIN production_events e
         ON e.session_id = t.session_id AND e.note_id = t.note_id
        AND e.event_type = 'targeted'
 GROUP BY s.id;

-- Um alvo por linha, para a tela conseguir dizer QUAL lema e em que turno.
CREATE VIEW v_violacao_de_a_itens AS
SELECT t.session_id, t.position, t.note_id,
       t.lemma_at_plan AS lemma_de,       -- ALEMÃO: C-F4-4 vale
       e.tutor_turn_idx, e.tutor_n_mencoes, e.echo_detector,
       t.produced
  FROM session_targets t
  JOIN production_events e
    ON e.session_id = t.session_id AND e.note_id = t.note_id
   AND e.event_type = 'targeted'
 WHERE t.modo = 'produktion' AND e.tutor_said_lemma = 1;

-- ============================================================== conjunto B
CREATE VIEW v_conjunto_b AS
SELECT t.session_id, t.position, t.note_id,
       t.lemma_at_plan AS lemma_de,       -- ALEMÃO: C-F4-4 vale
       coalesce(e.tutor_said_lemma, 0) AS dito,
       coalesce(e.tutor_n_mencoes, 0)   AS n_mencoes,
       e.tutor_turn_idx AS primeiro_turno,
       e.echo_detector,
       (SELECT count(*) FROM session_turns u WHERE u.session_id = t.session_id)
           AS n_turnos_da_sessao,
       s.duration_s,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'cobertura_de_b') AS legenda
  FROM session_targets t
  JOIN sessions s ON s.id = t.session_id
  LEFT JOIN production_events e
         ON e.session_id = t.session_id AND e.note_id = t.note_id
        AND e.event_type = 'targeted'
 WHERE t.modo = 'verstehen';

INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES

('violacao_de_a', 'v_violacao_de_a',
 'alvos do conjunto A na agenda da sessao (modo = produktion)', 0, 0, 1,
 'A tutora NUNCA deveria dizer um lema de A: sao a metrica-mestre, e o que o Bruno produz depois de ouvi-la e eco. Sessao 9: 3 de 8 (37,5 %). Nenhum dos tres virou produced, entao `vivos` nao foi inflado — mas isso e SORTE, nao mecanismo. NAO e falha dura da sessao de proposito: o modelo nao se controla e abortar perderia todo o resto. E o numero DEPENDE do detector de eco: com o v1 da Fase 2 ele sai menor, porque o v1 erra so para menos. `detector` diz qual regua mediu.',
 'F5.4'),

('cobertura_de_b', 'v_conjunto_b',
 'alvos do conjunto B na agenda da sessao (modo = verstehen)', 0, 0, 1,
 'Dito NAO e coberto. Na sessao 9 os dois lemas de B apareceram UMA vez cada, na MESMA frase, no turno 16 de 37, aos 130 s de 686 — os primeiros 19 % da aula. O teste da secao 7.1 (entender ser necessario para a conversa seguir) FALHA no transcript: a resposta do Bruno no turno 17 responde ao tema, nao aos verbos. E a terceira pergunta — houve turno dele que DEPENDESSE do lema? — NAO E AUTOMATIZAVEL: e juizo sobre o conteudo do turno, e nenhum proxy foi fabricado no lugar dela. n = 2 lemas, uma sessao.',
 'F5.4');
