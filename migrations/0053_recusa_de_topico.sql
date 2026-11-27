-- 0053 — a recusa da S1 sai do terminal e entra no banco.
--
-- `gramatica.escolher()` já recusa tópico incumprível desde a Fase 6 (F6.4) —
-- a S1 — e já devolve `avisos: list[str]` com o motivo formatado. O que não
-- existia era persistência: o aviso ia para `console.print(..., style=yellow)`
-- em `tutor/cli/session.py` e morria ali. Nenhuma sessão registrava QUAL
-- tópico foi pedido e recusado, quantos itens da classe a agenda tinha, nem
-- para qual tópico a escolha caiu.
--
-- `topic_recusals` grava isso. `topico_escolhido` é nullable porque, no caso
-- extremo em que nada sobra cumprível (`escolher()` já cobre isso, "S1:
-- NENHUM tópico cumprível sobrou"), a escolha final pode cair fora da classe
-- de propósito — e é o próprio `escolher()` quem decide isso, não esta
-- tabela.
--
-- Esta tabela é reaproveitada pelo Bloco 6 (Fase 7) para a recusa de cenário
-- de missão, quando ele existir — sem migration nova lá.

PRAGMA foreign_keys = ON;

CREATE TABLE topic_recusals (
    id                      INTEGER PRIMARY KEY,
    session_id              INTEGER NOT NULL REFERENCES sessions(id),
    topico_pedido           TEXT    NOT NULL,
    topico_escolhido        TEXT,
    classe_exigida          TEXT    NOT NULL,
    quantidade_exigida      INTEGER NOT NULL,
    quantidade_disponivel   INTEGER NOT NULL,
    created_at              TEXT    NOT NULL
);

CREATE INDEX idx_topic_recusals_session ON topic_recusals(session_id);
