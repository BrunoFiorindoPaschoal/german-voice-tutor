-- 0008: proveniência das duas métricas de fluência que NÃO saem do VAD.
--
-- `self_correction_count` e `filler_ratio` ficaram NULL a fase inteira porque
-- eles não são métrica de timing: nenhum dos dois é derivável dos segmentos do
-- Silero. Os dois saem do `transcript_verbatim` do avaliador batch — que é o
-- único texto do projeto obrigado a preservar hesitação e autocorreção (I-1).
-- O transcript da Live NÃO serve: ele normaliza, é exatamente o modo de falha
-- que o §10.1 mediu, e D-2 o proíbe como insumo de veredito.
--
-- Por isso a proveniência precisa de coluna própria. `computed_from` já existe
-- e vale 'silero_local' para as quatro métricas de timing; se estas duas
-- entrassem sob a mesma coluna, a linha passaria a mentir sobre metade de si.
--
-- E o RATIO vai acompanhado do numerador e do denominador de propósito: um
-- ratio sozinho não é auditável. Com `filler_count` e `verbatim_words` ao lado
-- dá para recontar à mão e para ver que o denominador é o verbatim do batch,
-- não as palavras do turno da Live.

PRAGMA foreign_keys = ON;

ALTER TABLE fluency_metrics ADD COLUMN filler_count INTEGER;
ALTER TABLE fluency_metrics ADD COLUMN verbatim_words INTEGER;
ALTER TABLE fluency_metrics ADD COLUMN text_metrics_from TEXT
    CHECK (text_metrics_from IS NULL
           OR text_metrics_from IN ('evaluator_verbatim'));
ALTER TABLE fluency_metrics ADD COLUMN text_metrics_at TEXT;
