-- Fase 1, F1.0. Decisão do Bruno em 2026-08-04: uma tabela só de erro.
--
-- `error_log` veio da 0001 e nunca recebeu uma linha (0 registros conferidos
-- antes deste DROP). `error_events` (0004) a substitui e faz o que ela não
-- fazia: guarda `engines_agree` e `confidence_tier`, sem os quais I-2 não é
-- expressável, e traz a taxonomia do §7 como CHECK.
--
-- Reversível: recriar `error_log` é copiar o DDL da 0001 de volta. Se a Fase 2
-- concluir que a coluna `source` do LanguageTool importa, ela volta como
-- ALTER em `error_events`, não como uma segunda tabela — o motivo de dropar é
-- justamente não ter duas fontes de verdade sobre a mesma coisa, que é a mesma
-- razão pela qual a 0003 trocou `production_state` de tabela para view.
--
-- `error_patterns` FICA: é agregação por categoria ao longo do tempo, não um
-- segundo log. Ela lê de `error_events` a partir daqui.

PRAGMA foreign_keys = ON;

DROP TABLE error_log;
