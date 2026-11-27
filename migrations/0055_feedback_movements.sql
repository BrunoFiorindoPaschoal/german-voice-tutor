-- Fase 7, bloco 4 — o instrumento de feedback ganha tabela.
--
-- ---------------------------------------------------------------------------
-- O problema que esta tabela resolve
-- ---------------------------------------------------------------------------
-- `tutor/evaluator/recasts.py` existe desde a Fase 4 e NUNCA escreveu uma
-- linha em lugar nenhum — o resultado vive e morre em `ResultadoRecast`
-- (memória) e em `data/sessions/<id>/recasts.md` (arquivo, não consultável
-- por SQL). E o desenho original só reconhecia UM movimento por par
-- (aluno, tutor): "isto foi um recast, categoria X" ou nada. Isso não separa
-- recast (correção implícita) de esclarecimento (pedido de reformulação, sem
-- correção nenhuma) — os dois são comportamentos pedagógicos diferentes e o
-- schema de "1 categoria por par" força os dois a competir pela mesma linha.
--
-- `feedback_movements` grava CADA movimento como linha própria. Um par pode
-- gerar zero, um ou (raramente) mais de um movimento — a cardinalidade não é
-- mais assumida pelo shape da tabela.
--
-- ---------------------------------------------------------------------------
-- `kind` — recast × esclarecimento, e por que os dois cabem na mesma tabela
-- ---------------------------------------------------------------------------
-- As duas coisas têm a mesma forma factual: (par de turnos) → (o que a
-- tutora fez em resposta). Separar em duas tabelas duplicaria FK, índice e
-- leitor da UI sem ganho — a distinção que importa é de CONTEÚDO (`kind`),
-- não de identidade estrutural.
--
-- ---------------------------------------------------------------------------
-- `ambiguous` sobrevive à migração do desenho original (recasts.py, ver
-- cabeçalho do módulo): é contado, nunca escondido. Um movimento marcado
-- ambíguo por quem o detectou (hoje: o Gemini; nunca um evento silencioso).
--
-- ---------------------------------------------------------------------------
-- Sem FK para `error_events`
-- ---------------------------------------------------------------------------
-- `precisao_recall()` já casa por CATEGORIA, não por id — alinhar trecho
-- falado ao vivo com trecho isolado no áudio exigiria alinhamento temporal
-- que a Live API não dá (R3, recasts.py). Uma FK aqui fabricaria uma
-- precisão que a comparação não tem.

PRAGMA foreign_keys = ON;

CREATE TABLE feedback_movements (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    -- `idx` é o índice do turno do ALUNO em `session_turns.idx` — a mesma
    -- chave que `recasts.montar_pares()` já usa para identificar o par.
    pair_idx      INTEGER NOT NULL,
    kind          TEXT    NOT NULL CHECK (kind IN ('recast', 'esclarecimento')),
    category      TEXT,
    original_de   TEXT    NOT NULL,
    corrected_de  TEXT    NOT NULL,
    ambiguous     INTEGER NOT NULL DEFAULT 0 CHECK (ambiguous IN (0, 1)),
    created_at    TEXT    NOT NULL
);

CREATE INDEX idx_feedback_movements_session ON feedback_movements(session_id);
CREATE INDEX idx_feedback_movements_kind ON feedback_movements(session_id, kind);
