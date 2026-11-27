-- Fase 2, F2.5 — a fila de escrita no Anki.
--
-- **Nada nesta tabela escreve na coleção.** Ela é a antessala: o que o avaliador
-- achou que merece virar card, esperando aprovação humana. O C-3 exige cinco
-- condições simultâneas para uma escrita acontecer, e "aprovação registrada" é
-- uma delas — é esta tabela que a registra.
--
-- === Por que uma tabela, e não uma lista em memória ======================
--
-- Porque rejeição precisa sobreviver. Sem persistir o "não", o mesmo candidato
-- reapareceria na revisão toda semana, e a revisão viraria trabalho repetido
-- até o Bruno parar de fazê-la. `status='rejected'` é dado, não descarte.
--
-- === A chave de idempotência da MONTAGEM ==================================
--
-- `UNIQUE (origin_kind, origin_id)`. Montar a fila duas vezes não duplica, e a
-- decisão já tomada sobre um candidato não é reaberta por uma remontagem. Note
-- que esta é a idempotência da FILA; a da ESCRITA é outra e mora no
-- `content_hash` mais o `note_id` devolvido pelo Anki (C-6).
--
-- === O hash é sobre texto NORMALIZADO =====================================
--
-- 39,5% das notes trazem `&nbsp;`. Hash sobre o texto cru faria uma limpeza no
-- Anki parecer milhares de cards novos — é o mesmo motivo do §5.4, e a função é
-- a mesma que a Fase 0 já usa (`tutor.anki.parser.content_hash`).

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS anki_write_queue (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT    NOT NULL,

    -- Origem RASTREÁVEL. Um card que aparece no deck sem que se saiba de que
    -- sessão e de que erro ele veio é um card que ninguém pode auditar depois.
    session_id  INTEGER REFERENCES sessions(id),
    origin_kind TEXT    NOT NULL CHECK (origin_kind IN ('error_event', 'lexical_gap')),
    origin_id   INTEGER NOT NULL,

    -- O conteúdo proposto. `Basic` com `Front`/`Back` é o note type único da
    -- coleção (6 903 notes, zero cloze, zero mídia) — não inventamos outro.
    front       TEXT    NOT NULL CHECK (trim(front) <> ''),
    back        TEXT    NOT NULL CHECK (trim(back)  <> ''),
    content_hash TEXT   NOT NULL,

    status      TEXT    NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'written')),

    -- Aprovação e rejeição, ambas com carimbo. O "não" vale tanto quanto o
    -- "sim": é ele que impede o candidato de voltar toda semana.
    decided_at  TEXT,
    decision_note TEXT,

    -- Preenchidos só depois da escrita de verdade.
    note_id     INTEGER,
    written_at  TEXT,

    -- `written` sem `note_id` seria afirmar escrita sem prova — mesma
    -- disciplina da CHECK de `production_events`.
    CHECK (status <> 'written' OR (note_id IS NOT NULL AND written_at IS NOT NULL)),
    -- E decisão sem carimbo não é decisão registrada (C-3).
    CHECK (status IN ('pending') OR decided_at IS NOT NULL),

    UNIQUE (origin_kind, origin_id)
);

CREATE INDEX IF NOT EXISTS ix_queue_status ON anki_write_queue (status);

-- Um mesmo conteúdo não é escrito duas vezes, venha de que origem vier: dois
-- erros diferentes de sessões diferentes podem propor o mesmo card. O índice é
-- parcial porque `pending` e `rejected` podem repetir conteúdo à vontade — o
-- que não pode repetir é o que foi PARA a coleção.
CREATE UNIQUE INDEX IF NOT EXISTS ix_queue_hash_escrito
    ON anki_write_queue (content_hash) WHERE status = 'written';
