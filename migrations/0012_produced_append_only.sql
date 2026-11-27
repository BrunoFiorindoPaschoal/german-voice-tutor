-- Fase 2, F2.16 — C-15: `produced` é FATO HISTÓRICO, não veredito revisável.
--
-- === O que forçou esta migration =========================================
--
-- O F2.12.b reavaliou a sessão 6 com o MESMO áudio, o MESMO commit
-- (15bb97823422) e o MESMO prompt do juiz. Medido em 2026-08-05:
--
--   evaluations 37→37 · asr_transcripts 74→74 · produced 7→7
--   MAS o CONJUNTO mudou: `fortschreiten` saiu, `Streich` entrou.
--
-- `Streich` não é da coorte; `fortschreiten` é. Resultado: `vivos` 6→5. Uma
-- reavaliação sem nenhuma mudança de código matou retroativamente um item vivo
-- da métrica-mestre.
--
-- O argumento não é estatístico. O Bruno DISSE aquela palavra no dia 4 de
-- agosto; isso aconteceu. Um segundo veredito do juiz sobre o mesmo áudio não
-- desdiz o fato — desdiz a opinião do juiz sobre o fato. A métrica mede o que
-- ele produziu, não o que o Gemini acha hoje que ele produziu.
--
-- === A consequência, declarada e não escondida (F2.16.d) ==================
--
-- A métrica passa a ser **monotônica por construção**: reavaliação só pode
-- AUMENTAR `vivos`. É deliberado, e o custo é conhecido — um falso positivo do
-- juiz nunca mais sai sozinho.
--
-- O que segura o custo é a âncora do I-1: o lema tem de estar no verbatim que o
-- próprio modelo emitiu no mesmo turno. E o verbatim é estável mesmo quando o
-- veredito não é — **36 dos 37 transcripts da C2 voltaram byte-idênticos** na
-- segunda rodada (medido 2026-08-05, F2.12.b). O que oscila é o juízo sobre o
-- texto, não o texto.
--
-- Remover um `produced` volta a ser possível, mas só por ato deliberado e
-- registrado: `DELETE` explícito com motivo, nunca como efeito colateral de
-- rodar o avaliador de novo.

PRAGMA foreign_keys = ON;

-- De onde veio a linha. `evaluator` é o caminho normal; `manual` é reinserção
-- deliberada, e nesse caso `provenance_note` é obrigatória na prática (o
-- comando manual a exige; a CHECK não consegue exigir por ser ALTER TABLE).
ALTER TABLE production_events ADD COLUMN provenance TEXT NOT NULL
    DEFAULT 'evaluator'
    CHECK (provenance IN ('evaluator', 'manual'));

-- Qual RODADA do avaliador originou a linha. Todas as linhas de uma mesma
-- execução compartilham o valor. É isto que permite olhar depois e saber que
-- `fortschreiten` veio da 1ª rodada e `Streich` da 2ª — a pergunta que não
-- tinha como ser respondida em 2026-08-05, porque a 1ª rodada não deixou marca.
-- NULL = linha anterior à 0012.
ALTER TABLE production_events ADD COLUMN eval_run_id TEXT;

-- Por quê, em português, para linhas `manual`. NULL para `evaluator`.
ALTER TABLE production_events ADD COLUMN provenance_note TEXT;

-- F2.16.b — a chave de idempotência. O Bruno pediu `(session_id, lemma)`; está
-- escrita com `note_id` porque §12 é explícito: **nunca use conteúdo de card
-- como chave**. O lema muda quando ele corrige o `Front` no Anki; o `note_id`
-- não. É a mesma chave, expressa no identificador estável.
--
-- Parcial de propósito: `targeted` tem uma linha por alvo por sessão e já é
-- garantido pelo `UNIQUE(session_id, note_id)` de `session_targets` a montante;
-- `failed` continua livre porque ainda não é escrito por ninguém e restringir
-- agora seria restringir no escuro.
CREATE UNIQUE INDEX IF NOT EXISTS ix_production_produced_unico
    ON production_events (session_id, note_id)
    WHERE event_type = 'produced';
