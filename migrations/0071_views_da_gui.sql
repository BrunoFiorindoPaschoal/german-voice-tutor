-- 2026-10-25 — redesign da GUI. Duas views de LEITURA para as telas de
-- histórico e de memória (C-F4-1: a camada de UI só lê view). Nenhuma das
-- duas é eixo: estão declaradas em `tests/test_eixos.py::NAO_SAO_EIXOS`.

-- Os erros que o avaliador gravou, linha a linha, para ficarem ao lado da
-- transcrição da sessão. As mesmas linhas que `v_sessoes.n_erros` conta.
CREATE VIEW v_erros_da_sessao AS
SELECT e.session_id, e.id, e.category, e.evidence_de, e.correction_de,
       e.severity, e.confidence_tier, e.engines_agree, e.corrected_to_user
  FROM error_events e;

-- O dossiê é versionado por sessão (0069): uma linha por sessão resumida.
-- A tela de memória mostra o atual e as versões anteriores.
CREATE VIEW v_dossie_versoes AS
SELECT d.session_id, d.texto_de, d.created_at, s.started_at
  FROM dossie d
  JOIN sessions s ON s.id = d.session_id;
