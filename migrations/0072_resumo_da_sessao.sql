-- 2026-10-25 — redesign da GUI, Fase 2. Depois do `fim`, a tela ao vivo
-- pergunta se a memória da aula já foi gravada (C-F4-1: a UI só lê view).
-- Não é eixo: declarada em `tests/test_eixos.py::NAO_SAO_EIXOS`.
CREATE VIEW v_resumo_da_sessao AS
SELECT session_id, linha_de, created_at
  FROM session_summaries;
