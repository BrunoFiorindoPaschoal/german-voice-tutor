-- Fase 4, bloco 7 — `lexical_gap` entra no gate de `pal/s`.
--
-- ---------------------------------------------------------------------------
-- O deliverable, primeiro, porque ele é curto e é zero
-- ---------------------------------------------------------------------------
-- "Quantos `lexical_gap` das sessões 6–8 o gate reprova retroativamente?"
--
--   **0 de 0.** A tabela `lexical_gaps` tem ZERO linhas. As três sessões
--   avaliadas produziram 26 `error_events` e nenhum `lexical_gap`.
--
-- Não é 0 % de reprovação: é ausência de denominador. O caminho de
-- `lexical_gap` existe em `queue.candidatos()` desde a Fase 2, tem teste, e
-- **nunca recebeu uma linha** — o avaliador não a preenche. Isso é dívida
-- declarada, não achado desta fase, e o Bruno decidiu em 2026-08-06 seguir com
-- a tabela vazia em vez de fabricar dado para exercitá-la.
--
-- Vale registrar o que existe ao lado: `error_events` tem a categoria
-- `lexikalische_luecke`, com **4 eventos** (2 na sessão 6, 2 na 8), todos tier
-- `alta`. São coisas diferentes — a categoria descreve um erro no que ele
-- disse; a tabela descreve uma palavra que ele **não tinha**. Confundi-las
-- daria um denominador de 4 que não é o denominador pedido.
--
-- ---------------------------------------------------------------------------
-- Por que a implementação exigia uma coluna nova
-- ---------------------------------------------------------------------------
-- `gate.taxas_por_error_event` chega ao áudio por
-- `error_events.evaluation_id → evaluations.transcript_id → asr_transcripts`.
-- **`lexical_gaps` não tinha `evaluation_id`**, e sem ele não há caminho até o
-- segmento: o gate não teria o que medir, e "o gate agora cobre lexical_gap"
-- seria uma linha de código verdadeira e uma afirmação falsa.
--
-- A coluna entra NULL-ável porque a tabela está vazia — não há backfill
-- possível nem necessário.

PRAGMA foreign_keys = ON;

ALTER TABLE lexical_gaps ADD COLUMN evaluation_id INTEGER REFERENCES evaluations(id);
CREATE INDEX idx_lexgap_eval ON lexical_gaps(evaluation_id);
