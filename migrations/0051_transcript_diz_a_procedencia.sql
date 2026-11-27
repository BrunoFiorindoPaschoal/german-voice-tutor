-- 0051 — o transcript diz de onde o turno veio, e não chama 0 o que não mediu.
--
-- Reconstruídas as sessões 16 e 17 (migration 0050), o transcript passou a
-- mostrar **«0 palavras»** nos turnos anteriores ao span da legenda. Eles não
-- têm `text_live` — o F6.18 fez o alemão só sair do processo enquanto há span
-- aberto —, então `n_palavras('')` dá zero, corretamente.
--
-- O problema não é o zero: é o zero **sozinho**. O canal contou 38 palavras
-- nesses 3 turnos da sessão 16 e 117 nesses 6 turnos da 17. Uma tela dizendo
-- «0» sobre um turno em que o Bruno falou 7 palavras é a legenda errada do
-- achado 7 da Fase 4 — a ausente faz perguntar, a errada faz decidir.
--
-- `n_palavras` NÃO muda, e isso é deliberado: ela é a mesma definição que
-- `v_quota_fala` usa, registrada uma vez em runtime, e mexer nela aqui faria
-- dois números que deveriam ser um. O que entra é o par que faltava —
-- `procedencia`, para saber a pergunta, e `n_palavras_do_canal`, para a
-- resposta que existe.

DROP VIEW v_transcript;

CREATE VIEW v_transcript AS
SELECT t.session_id, t.idx, t.speaker,
       t.text_live,                      -- ALEMÃO: C-F4-4 vale
       n_palavras(t.text_live) AS n_palavras,
       t.started_ms, t.ended_ms,
       t.interrompida,
       t.texto_nao_falado,               -- ALEMÃO: C-F4-4 vale
       n_palavras(t.texto_nao_falado) AS n_palavras_nao_faladas,
       t.audio_reproduzido_ms, t.audio_recebido_ms,
       -- Migration 0050. `backend` é o coletor do pipeline; `canal` e
       -- `canal_sem_texto` são reconstrução do `live.jsonl`.
       t.procedencia,
       -- Só é preenchida quando NÃO há texto. Ter as duas contagens no mesmo
       -- turno seria ter duas fontes para um número, que é como nasce a
       -- discordância silenciosa.
       t.n_palavras_do_canal,
       (SELECT b.kind FROM session_blocks b
         WHERE b.session_id = t.session_id
           AND t.started_ms >= b.t_start_ms
           AND (b.t_end_ms IS NULL OR t.started_ms <= b.t_end_ms)
         ORDER BY b.t_start_ms LIMIT 1) AS bloco
  FROM session_turns t;
