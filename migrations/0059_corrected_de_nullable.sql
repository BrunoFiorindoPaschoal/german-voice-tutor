-- Fase 7, pós-bloco 9 — `feedback_movements.corrected_de` vira NULLABLE.
--
-- ---------------------------------------------------------------------------
-- O problema que este conserto resolve
-- ---------------------------------------------------------------------------
-- A sessão 21 foi a primeira sessão `--missao` avaliada de verdade, e
-- `tutor eval run -s 21` quebrou: `IntegrityError: NOT NULL constraint
-- failed: feedback_movements.corrected_de`.
--
-- A causa é um descompasso entre schema e semântica que a fixture do Bloco
-- 4.2 nunca expôs — `baselines/feedback_movements/fixture.yaml` (n=20) não
-- contém NENHUM `esclarecimento` (diário do projeto já registra isso). `kind
-- IN ('recast', 'esclarecimento')` diz claramente: recast CORRIGE (tem forma
-- corrigida); esclarecimento PERGUNTA, sem corrigir nada ("`esclarecimento`
-- hat NIE eine `category` — sie korrigiert nichts", `recasts.py::INSTRUCAO`).
-- Sem forma corrigida para relatar, o Gemini devolveu `"corrected_de": null`
-- no JSON — e `item.get("corrected_de", "")` só aplica o default `""`
-- quando a CHAVE está ausente, nunca quando ela existe com valor `null`.
-- `corrected_de` chegou `None` em `RecastDetectado`, e a coluna `NOT NULL`
-- recusou o INSERT.
--
-- ---------------------------------------------------------------------------
-- O conserto é de schema, não só de código
-- ---------------------------------------------------------------------------
-- `corrected_de` NULL para `esclarecimento` não é dado faltando — é o fato
-- correto: não existe forma corrigida porque não houve correção. Forçar uma
-- string vazia esconderia isso atrás de um valor que parece dado. A coluna
-- vira NULLABLE, com CHECK que mantém a garantia para `recast` (que SEMPRE
-- tem forma corrigida, por definição) e exige NULL para `esclarecimento`.
--
-- `tutor/evaluator/recasts.py` também muda nesta mesma rodada: o tipo de
-- `RecastDetectado.corrected_de` vira `str | None`, e a leitura do JSON usa
-- `item.get("corrected_de") or None` — não `.get(..., "")` — para não
-- confundir "chave ausente" com "veio null".
--
-- ---------------------------------------------------------------------------
-- Nenhuma tabela filha referencia `feedback_movements`; a reconstrução é
-- simples, sem a dança de `PRAGMA foreign_keys` que `session_blocks`
-- (migration 0056) precisou.

PRAGMA foreign_keys = ON;

CREATE TABLE feedback_movements_novo (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    pair_idx      INTEGER NOT NULL,
    kind          TEXT    NOT NULL CHECK (kind IN ('recast', 'esclarecimento')),
    category      TEXT,
    original_de   TEXT    NOT NULL,
    corrected_de  TEXT,
    ambiguous     INTEGER NOT NULL DEFAULT 0 CHECK (ambiguous IN (0, 1)),
    created_at    TEXT    NOT NULL,
    CHECK (
        (kind = 'recast' AND corrected_de IS NOT NULL) OR
        (kind = 'esclarecimento' AND corrected_de IS NULL)
    )
);

INSERT INTO feedback_movements_novo
    SELECT id, session_id, pair_idx, kind, category, original_de,
           corrected_de, ambiguous, created_at
    FROM feedback_movements;

DROP TABLE feedback_movements;
ALTER TABLE feedback_movements_novo RENAME TO feedback_movements;

CREATE INDEX idx_feedback_movements_session ON feedback_movements(session_id);
CREATE INDEX idx_feedback_movements_kind ON feedback_movements(session_id, kind);
