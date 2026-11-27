-- Fase 3, F3.4. Barge-in — o cumprimento do C-F3-7 no lado do TEXTO.
--
-- O lado do áudio já estava certo, e por posição no pipeline, não por código:
-- o `AudioBufferProcessor` fica DEPOIS do `transport.output()`, e o
-- `BaseOutputTransport` só empurra adiante o frame que o `write_audio_frame`
-- aceitou (`base_output.py:906-915`). Numa interrupção a fila de saída é
-- esvaziada (`:551-571`) e aquele áudio nunca é escrito — logo nunca chega ao
-- `bot_raw.wav`.
--
-- O lado do texto estava errado, e quem documenta o porquê é o próprio
-- Pipecat (`gemini_live/llm.py:2010-2015`):
--
--   « on an interruption our recorded context will contain some text that was
--     actually never spoken. »
--
-- O servidor manda a transcrição de saída ADIANTADA em relação ao áudio. Cada
-- `TTSTextFrame` é empurrado assim que chega. Interrompida a fala, o áudio
-- para e o texto já empurrado fica — e o avaliador receberia frases que o
-- Bruno nunca ouviu. Pior para a métrica de recast (F1.5), que compararia a
-- correção da tutora com uma correção que não foi dita.
--
-- === Por que quatro colunas e não um booleano ==========================
--
-- `interrompida` sozinha diria que houve corte e não permitiria auditá-lo. As
-- outras três são o que o C-F3-7 chama de «registre o ponto»:
--
--   `audio_reproduzido_ms`  o que saiu no dispositivo
--   `audio_recebido_ms`     o que tinha chegado do servidor
--   `texto_nao_falado`      o trecho descartado, INTEIRO
--
-- A diferença entre as duas primeiras é o que a interrupção jogou fora. A
-- terceira existe porque texto apagado em silêncio é indistinguível de falha
-- de transcrição — e este projeto já perdeu tempo demais com falha silenciosa.
--
-- `texto_nao_falado` NÃO é `text_live` e não entra no avaliador. Esse é o
-- ponto inteiro da coluna existir separada em vez de o texto ser concatenado.
--
-- === O erro do corte, declarado ========================================
-- O relógio do corte é «áudio recebido quando este fragmento de texto
-- chegou». Como o texto vem adiantado, um fragmento carimbado em X ms
-- descreve áudio numa posição >= X ms: o corte preserva de leve A MAIS. Nunca
-- corta fala real, que é o lado certo de errar — a alternativa sumiria com
-- produção do Bruno, e produção é a métrica-mestre do projeto.

ALTER TABLE session_turns ADD COLUMN interrompida INTEGER NOT NULL DEFAULT 0;
ALTER TABLE session_turns ADD COLUMN audio_reproduzido_ms INTEGER;
ALTER TABLE session_turns ADD COLUMN audio_recebido_ms INTEGER;
ALTER TABLE session_turns ADD COLUMN texto_nao_falado TEXT;
