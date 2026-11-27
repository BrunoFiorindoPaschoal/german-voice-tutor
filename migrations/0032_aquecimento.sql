-- Fase 5, bloco 6 — a abertura humana vira bloco, e por isso conta.
--
-- ===========================================================================
-- Por que um bloco novo, e não a conversa livre
-- ===========================================================================
-- A abertura já era desenho declarado — `prompt._einstieg_de()`, e o F2.13.a a
-- esvaziou de lemas de propósito depois que a tutora disse `Tätigkeit` no turno
-- 0 da sessão 6. Mas ela não era **bloco**: as palavras dela caíam no bloco de
-- gramática da sessão 9, porque tudo entre 0 e 600 000 ms caía ali.
--
-- Isso tem uma consequência direta no número da tela: a quota do bloco de
-- gramática incluía a conversa de aquecimento, que é justamente onde o Bruno
-- fala mais. Separar não é organização — é tirar do denominador do drill uma
-- fala que não é do drill.
--
-- ===========================================================================
-- Uma premissa do enunciado que o código contradiz, e o que eu fiz com ela
-- ===========================================================================
-- O enunciado pede `kind = 'aquecimento'`. O CHECK da 0022 já tinha um valor
-- não usado com esse papel: **`gruss`**. Ele nunca foi escrito por ninguém —
-- `grep` devolve só a migration.
--
-- Mantive o nome do enunciado, e não por obediência: `gruss` é cumprimento, e a
-- primeira coisa que `_einstieg_de()` proíbe é justamente cumprimentar
-- («kein "Wie geht es dir?", keine Begrüßungsfloskel»). Um bloco chamado
-- "cumprimento" cujo prompt proíbe cumprimentar é o tipo de nome que engana
-- quem lê a tabela seis meses depois. `gruss` continua no CHECK, continua sem
-- uso, e continua sendo o valor que ninguém deve escrever.
--
-- Trocar o CHECK exige reconstruir a tabela, e a reconstrução é segura aqui por
-- um motivo verificado e não suposto: `session_tasks` — a única filha — tem
-- ZERO linhas no banco real, e `session_blocks` tem duas, ambas da sessão 9.

-- `legacy_alter_table` é obrigatório aqui, e a razão é a mensagem que o SQLite
-- dá sem ele: «error in view v_sessoes: no such table: main.session_blocks».
-- No modo moderno, o RENAME revalida toda view e todo gatilho do banco e as
-- reescreve; as cinco views que citam `session_blocks` são revalidadas no
-- instante em que a tabela velha já sumiu e a nova ainda tem outro nome. No
-- modo legado ele renomeia e pronto — que é o que se quer, porque as views já
-- dizem `session_blocks` e vão resolver para a tabela nova pelo nome.
PRAGMA legacy_alter_table = ON;
PRAGMA foreign_keys = ON;

DROP TRIGGER trg_bloco_exige_formato;
DROP INDEX idx_sblocks_sess;

CREATE TABLE session_blocks_novo (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    kind        TEXT    NOT NULL CHECK (kind IN ('gruss', 'aquecimento',
                                                 'grammatik', 'gespraech')),
    t_start_ms  INTEGER NOT NULL CHECK (t_start_ms >= 0),
    t_end_ms    INTEGER CHECK (t_end_ms IS NULL OR t_end_ms >= t_start_ms),
    category    TEXT REFERENCES grammar_topics(category),
    created_at  TEXT    NOT NULL,
    fronteira   TEXT    NOT NULL DEFAULT 'alvo'
                CHECK (fronteira IN ('alvo', 'marca', 'sessao')),
    marca_turn_idx INTEGER,
    tarefas_alvo   INTEGER CHECK (tarefas_alvo IS NULL OR tarefas_alvo >= 1),
    UNIQUE (session_id, kind, t_start_ms),
    CHECK (kind <> 'grammatik' OR category IS NOT NULL)
);

INSERT INTO session_blocks_novo
    (id, session_id, kind, t_start_ms, t_end_ms, category, created_at,
     fronteira, marca_turn_idx, tarefas_alvo)
SELECT id, session_id, kind, t_start_ms, t_end_ms, category, created_at,
       fronteira, marca_turn_idx, tarefas_alvo
  FROM session_blocks;

DROP TABLE session_blocks;
ALTER TABLE session_blocks_novo RENAME TO session_blocks;

CREATE INDEX idx_sblocks_sess ON session_blocks(session_id, t_start_ms);

CREATE TRIGGER trg_bloco_exige_formato
BEFORE INSERT ON session_blocks
WHEN (SELECT formato FROM sessions WHERE id = NEW.session_id) <> 'dois_blocos'
BEGIN
    SELECT RAISE(ABORT, 'sessao marcada livre nao pode ter session_blocks — o controle do experimento e justamente a sessao sem blocos, e misturar os dois faria o numero do controle virar o numero do tratamento sem ninguem ver');
END;

-- O furo simétrico, que a 0028 fechou para o UPDATE e que a reconstrução
-- apagaria junto com a tabela se não estivesse aqui: o bloco não pode ser
-- apagado a ponto de deixar uma sessão `dois_blocos` sem bloco nenhum.
CREATE TRIGGER trg_bloco_nao_some_todo
BEFORE DELETE ON session_blocks
WHEN (SELECT count(*) FROM session_blocks b
       WHERE b.session_id = OLD.session_id) = 1
 AND (SELECT formato FROM sessions WHERE id = OLD.session_id) = 'dois_blocos'
BEGIN
    SELECT RAISE(ABORT, 'apagar o ultimo bloco de uma sessao dois_blocos a deixaria declarada como tratamento e medida como controle');
END;

-- ------------------------------------------------------------- a versao 3
INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES
('dois_blocos', 3,
 'A abertura humana virou BLOCO proprio (kind = aquecimento), com fronteira propria e marca propria. As palavras dela sairam do denominador do bloco de gramatica, onde caiam por acidente da janela de 0 a 600 000 ms — e e ali que o Bruno mais fala. A quota por bloco de uma sessao v3 nao e comparavel com a de uma v2.',
 '2026-08-08');
