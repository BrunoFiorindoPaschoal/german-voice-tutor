-- Fase 5, F5.14 — a QUARTA baixa da reavaliação, e o registro que faltava.
--
-- ===========================================================================
-- A pergunta que o §8.5 mandou fazer, e a resposta
-- ===========================================================================
-- O fechamento parcial termina assim: «Antes da próxima reavaliação, a
-- pergunta é "o que mais foi congelado a partir de `asr_transcripts`?", e a
-- resposta não é óbvia por inspeção — foi um teste que a deu.»
--
-- Feita a pergunta em 2026-08-08, a resposta tem quatro nomes. Três já
-- estavam:
--
--   1. `bruno_facts.evidence_segment_id` (FK) — F5.12, religado pela chave
--      natural `(session_id, segment_idx, config_label)`.
--   2. `anki_write_queue` (indireto, via `error_events.id`) — F5.13, religado
--      pela chave de conteúdo da origem. 16 órfãs em 2026-08-08.
--   3. `baselines/asr_hallucination/` (fora do banco) — F5.12.b, a fixture do
--      V-3, com rótulo HUMANO. Não é regenerada; a divergência mora em
--      `DEFASADOS`.
--
-- E o quarto ninguém tinha olhado:
--
--   4. **`lt_matches`.** O LanguageTool congela `trecho`, `offset_chars` e
--      `length_chars` sobre o texto de um transcript, e a tabela **não está**
--      em `_DERIVADOS` — reavaliar não a apaga nem a avisa.
--
-- ===========================================================================
-- Medido, não suposto — 2026-08-08, contra o banco real
-- ===========================================================================
-- 82 linhas, nas sessões 6 (23), 7 (9) e 8 (50). **As três foram
-- reavaliadas.** Depois da reavaliação:
--
--   * **39 de 82** têm `trecho` que não ocorre em NENHUM transcript atual
--     daquele `(session_id, segment_idx)`;
--   * **41 de 82** têm `offset_chars`/`length_chars` que não recortam o
--     `trecho` em nenhum deles.
--
-- Um offset que aponta para outro lugar do texto é a versão de caractere da
-- «legenda errada é pior que legenda ausente»: ele não falha, ele recorta a
-- palavra errada e a mostra como achado do LanguageTool.
--
-- ===========================================================================
-- O que esta migration decide
-- ===========================================================================
-- **Não apaga nada**, e a decisão é a mesma que a fixture do V-3 recebeu: um
-- dado congelado que defasou é informação sobre a defasagem, e apagá-lo
-- destrói a única prova de que ela existiu. `lt_matches` também NÃO entra em
-- `_DERIVADOS` por isso.
--
-- Marca. `defasado_em` diz «o transcript sob esta linha foi substituído depois
-- que ela foi escrita». E marca **por sessão**, não pelas 39 que quebraram:
-- uma linha que ainda casa por substring pode estar casando por acaso em outro
-- ponto do texto, e o custo dos dois erros não é o mesmo. Falhar em medir,
-- nunca medir errado.
--
-- Rodar o LanguageTool de novo custa **zero cota** (servidor local, LGPL) e
-- limpa a marca: `tutor eval languagetool --session N` já apaga e reescreve as
-- linhas da sessão.

PRAGMA foreign_keys = ON;

ALTER TABLE lt_matches ADD COLUMN defasado_em TEXT;

-- Qual texto foi checado. Sem isto, «o trecho ainda existe?» é uma busca por
-- substring em todos os transcripts do segmento — que foi como a defasagem
-- teve de ser medida acima, e é aproximação, não verificação. As linhas
-- antigas ficam NULL porque o CLI usava `GROUP BY segment_idx` e não gravava
-- qual engine tinha vencido o grupo: inventar o rótulo agora seria afirmar o
-- que não se sabe.
ALTER TABLE lt_matches ADD COLUMN config_label TEXT;
ALTER TABLE lt_matches ADD COLUMN texto_hash   TEXT;

-- As sessões 5 a 9 foram reavaliadas em 2026-08-08 (F5.12). Das três com
-- linhas de LanguageTool, todas as três estão nessa lista.
UPDATE lt_matches
   SET defasado_em = '2026-08-08'
 WHERE session_id IN (5, 6, 7, 8, 9);

CREATE INDEX IF NOT EXISTS idx_lt_matches_defasado
    ON lt_matches(defasado_em) WHERE defasado_em IS NOT NULL;
