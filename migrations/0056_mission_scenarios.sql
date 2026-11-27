-- Fase 7, bloco 6 — a missão ganha lugar no CHECK de `session_blocks`, uma
-- tabela de cenários (dado versionado, NUNCA gerado por LLM em runtime) e a
-- tabela irmã de `session_tasks` para o que ela produz.
--
-- ---------------------------------------------------------------------------
-- Onde a missão fica (decisão do Bruno, resposta ao STOP POINT A, §4)
-- ---------------------------------------------------------------------------
-- A missão ocupa o lugar do `grammatik` — entre as duas marcas de fronteira
-- que já existem — e NÃO absorve o `gespraech`. `kind='mission'` entra no
-- CHECK ao lado de `grammatik`, não no lugar dele: o formato que já rodou
-- (`dois_blocos/v3`, `v4`) continua com `kind='grammatik'`, e uma sessão
-- futura escolhe UM dos dois para o bloco do meio — nunca os dois juntos
-- (ver `trg_bloco_mission_ou_grammatik_nao_ambos` abaixo).
--
-- ---------------------------------------------------------------------------
-- `mission_scenarios` — dado versionado, seed fixo
-- ---------------------------------------------------------------------------
-- Seis cenários (regra do Bruno: 4 a 6), cada um cumprível em >=15 das 18
-- agendas reais medidas por `scripts/mission_scenarios_candidatos.py`
-- (PROPOSTA-MISSAO-TBLT.md §3.1). `exigencia_classe` é NULL para os
-- cenários cujo foco gramatical não depende de substantivo/verbo da agenda
-- (o mesmo padrão de `EXIGENCIA` em `gramatica.py`, onde `(None, 0)`
-- significa "Fragen/Orte/Hauptsätze inventados").
--
-- `foco_categoria` referencia `grammar_topics(category)` — a missão tem um
-- alvo gramatical declarado, igual ao drill, e reaproveita a MESMA máquina
-- de recusa (Bloco 1.3, `topic_recusals`) sem coluna nova ali.
--
-- ---------------------------------------------------------------------------
-- `session_missions` — mirror simplificado de `session_tasks`
-- ---------------------------------------------------------------------------
-- Simplificado de propósito: `session_tasks` chegou à forma atual depois de
-- QUATRO rodadas de bug real contra sessões reais (F5.16 reemissão, F5.20
-- fechamento às cegas, F5.25 corte de frase, F5.26 resposta antes da
-- emissão) — nenhuma dessas defesas foi observada em sessão de missão
-- nenhuma, porque nenhuma rodou ainda. Fabricá-las agora seria o oposto do
-- método que o próprio projeto usa (medir antes de proteger). O que existe
-- aqui é o suficiente para a PRIMEIRA sessão medir alguma coisa; o
-- endurecimento é trabalho de quando ela acontecer, com sintoma real na
-- mesa — mesmo argumento do `NAO_CALIBRADO` em outros lugares deste projeto.

PRAGMA legacy_alter_table = ON;
PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- Por que este PRAGMA acabou precisando de par (ligado no fim, não só no
-- início) — achado contra o banco REAL, não suposto
-- ---------------------------------------------------------------------------
-- O precedente da migration 0032 (mesma reconstrução de `session_blocks`)
-- não precisou desligar FK porque, na época, `session_tasks` tinha ZERO
-- linhas. Hoje `session_tasks` e `session_legend_spans` têm linhas de
-- verdade (sessões 9-19) referenciando `session_blocks(id)` — e
-- `DROP TABLE session_blocks` com FK ligado falha com
-- "FOREIGN KEY constraint failed", **depois** de `CREATE TABLE
-- session_blocks_novo` e do `INSERT ... SELECT` já terem sido
-- commitados por `executescript` (que não é atômico entre statements).
-- Isso foi descoberto rodando contra o banco real e deixou uma tabela
-- `mission_scenarios` órfã e `session_blocks_novo` pendurada — limpo à
-- mão, e o motivo desta nota é não repetir o erro.
--
-- `PRAGMA foreign_keys = OFF` como PRIMEIRO statement do script funciona
-- (testado: `db.applied_versions()` roda ANTES do `executescript`, então
-- nenhuma transação de escrita está aberta quando o pragma roda) — ao
-- contrário do que o comentário da migration 0037 registrava sobre este
-- mesmo pragma ser "no-op dentro de transação". As duas coisas não se
-- contradizem: aqui o pragma É a primeira instrução do script.

CREATE TABLE mission_scenarios (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    nome                TEXT    NOT NULL UNIQUE,
    papel_de            TEXT    NOT NULL,       -- em alemão: quem o Bruno é
    problema_de         TEXT    NOT NULL,       -- em alemão: o que precisa resolver
    milestones_de       TEXT    NOT NULL,       -- JSON: lista de 3-4 strings em alemão
    foco_categoria      TEXT    NOT NULL REFERENCES grammar_topics(category),
    exigencia_classe    TEXT    CHECK (exigencia_classe IN ('nomen', 'verb') OR
                                        exigencia_classe IS NULL),
    exigencia_quantidade INTEGER NOT NULL DEFAULT 0 CHECK (exigencia_quantidade <= 3),
    ativo               INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    created_at          TEXT    NOT NULL
);

-- Cada campo de texto é UM literal só (SQLite não concatena literais
-- adjacentes como C faz — a primeira versão desta migration quebrava por
-- isso). Onde o texto precisa quebrar de linha por legibilidade, `||` une
-- os pedaços explicitamente.
INSERT INTO mission_scenarios
    (nome, papel_de, problema_de, milestones_de, foco_categoria,
     exigencia_classe, exigencia_quantidade, created_at) VALUES
('wohnungssuche',
 'Du hast gerade eine Wohnung besichtigt und mehrere Mängel entdeckt.',
 'Verhandle mit der Vermieterin (der Tutorin), welche Mängel vor dem ' ||
 'Einzug behoben werden müssen und ob die Miete deswegen sinkt.',
 '["Du hast mindestens drei Mängel konkret benannt.", ' ||
 '"Du hast eine Frist für die Reparatur vorgeschlagen.", ' ||
 '"Ihr habt euch auf einen Punkt geeinigt (Miete oder Reparatur)."]',
 'adjektivdeklination', 'nomen', 3, datetime('now')),
('kundenbeschwerde',
 'Ein online bestelltes Gerät kam beschädigt an.',
 'Verhandle mit dem Kundenservice (der Tutorin) Rückerstattung oder ' ||
 'Ersatz, und was passiert, wenn das nächste Gerät auch defekt ist.',
 '["Du hast das Problem konkret beschrieben.", ' ||
 '"Du hast eine Lösung vorgeschlagen (Erstattung ODER Ersatz).", ' ||
 '"Ihr habt eine Bedingung für den Fall besprochen, dass es wieder schiefgeht."]',
 'konjunktiv', NULL, 0, datetime('now')),
('terminverschiebung',
 'Zwei Termine bei der Arbeit überschneiden sich am selben Nachmittag.',
 'Verhandle mit einer Kollegin (der Tutorin), welcher Termin verschoben ' ||
 'wird und auf wann.',
 '["Du hast den Konflikt erklärt (warum die beiden sich überschneiden).", ' ||
 '"Du hast einen neuen Zeitpunkt vorgeschlagen.", ' ||
 '"Ihr habt euch geeinigt, welcher Termin bleibt."]',
 'verbstellung', NULL, 0, datetime('now')),
('wegverhandlung',
 'Du triffst dich mit jemandem an einem Ort, den keiner von euch genau kennt.',
 'Verhandle mit der Tutorin einen Treffpunkt und wie ihr euch dort findet.',
 '["Du hast einen konkreten Treffpunkt vorgeschlagen.", ' ||
 '"Du hast beschrieben, woran man den Ort erkennt.", ' ||
 '"Ihr habt eine Uhrzeit UND einen Plan B vereinbart, falls ihr euch verpasst."]',
 'wechselpraeposition', NULL, 0, datetime('now')),
('reklamation_telefon',
 'Du beschwerst dich zuerst formell am Telefon, dann informell bei einer ' ||
 'Kollegin über denselben Fall.',
 'Wechsle das Register, ohne den Inhalt der Beschwerde zu verlieren.',
 '["Der formelle Teil ist tatsächlich formell (Register).", ' ||
 '"Der informelle Teil ist erkennbar anders formuliert.", ' ||
 '"Der Kern der Beschwerde bleibt in beiden Teilen derselbe."]',
 'register', NULL, 0, datetime('now')),
('bewerbungsgespraech',
 'Du bist in einem Vorstellungsgespräch für eine Stelle mit unklar ' ||
 'verteilten Aufgaben.',
 'Verhandle mit der Interviewerin (der Tutorin), wer wofür zuständig ist.',
 '["Du hast mindestens drei Aufgaben benannt, die zur Rolle gehören sollen.", ' ||
 '"Du hast eine Aufgabe genannt, die NICHT zu deiner Rolle gehören soll.", ' ||
 '"Ihr habt eine grobe Aufteilung besprochen."]',
 'kasus_rektion', 'verb', 3, datetime('now'));

-- ------------------------------------------------- session_blocks.kind
--
-- OFF só a partir daqui: `session_tasks` e `session_legend_spans`
-- referenciam `session_blocks(id)` de verdade (sessões 9-19), e o
-- `DROP TABLE session_blocks` abaixo falharia com elas presas por FK. Ver
-- a nota grande no topo do arquivo.
PRAGMA foreign_keys = OFF;

DROP TRIGGER trg_bloco_exige_formato;
DROP TRIGGER trg_bloco_nao_some_todo;
DROP INDEX idx_sblocks_sess;

CREATE TABLE session_blocks_novo (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    kind        TEXT    NOT NULL CHECK (kind IN ('gruss', 'aquecimento',
                                                 'grammatik', 'gespraech',
                                                 'mission')),
    t_start_ms  INTEGER NOT NULL CHECK (t_start_ms >= 0),
    t_end_ms    INTEGER CHECK (t_end_ms IS NULL OR t_end_ms >= t_start_ms),
    category    TEXT REFERENCES grammar_topics(category),
    created_at  TEXT    NOT NULL,
    fronteira   TEXT    NOT NULL DEFAULT 'alvo'
                CHECK (fronteira IN ('alvo', 'marca', 'sessao')),
    marca_turn_idx INTEGER,
    tarefas_alvo   INTEGER CHECK (tarefas_alvo IS NULL OR tarefas_alvo >= 1),
    mission_scenario_id INTEGER REFERENCES mission_scenarios(id),
    UNIQUE (session_id, kind, t_start_ms),
    CHECK (kind <> 'grammatik' OR category IS NOT NULL),
    CHECK (kind <> 'mission' OR mission_scenario_id IS NOT NULL)
);

INSERT INTO session_blocks_novo
    (id, session_id, kind, t_start_ms, t_end_ms, category, created_at,
     fronteira, marca_turn_idx, tarefas_alvo)
SELECT id, session_id, kind, t_start_ms, t_end_ms, category, created_at,
       fronteira, marca_turn_idx, tarefas_alvo
  FROM session_blocks;

DROP TABLE session_blocks;
ALTER TABLE session_blocks_novo RENAME TO session_blocks;

-- ON outra vez. `RAISE()` só funciona DENTRO de um trigger (testado — fora
-- dele é erro de sintaxe), então não há como abortar o script daqui com uma
-- verificação SQL solta; a garantia é por construção: o `INSERT ... SELECT`
-- acima copia `id` explicitamente, então `session_tasks.block_id` e
-- `session_legend_spans` continuam apontando para os MESMOS ids depois da
-- troca de tabela. `PRAGMA foreign_key_check` foi rodado à mão contra o
-- banco real depois desta migration — zero linhas — e
-- `tests/test_missao.py` mais os testes de `session_tasks`/legenda
-- existentes cobrem a garantia daqui em diante.
PRAGMA foreign_keys = ON;

CREATE INDEX idx_sblocks_sess ON session_blocks(session_id, t_start_ms);

CREATE TRIGGER trg_bloco_exige_formato
BEFORE INSERT ON session_blocks
WHEN (SELECT formato FROM sessions WHERE id = NEW.session_id) <> 'dois_blocos'
BEGIN
    SELECT RAISE(ABORT, 'sessao marcada livre nao pode ter session_blocks — o controle do experimento e justamente a sessao sem blocos, e misturar os dois faria o numero do controle virar o numero do tratamento sem ninguem ver');
END;

CREATE TRIGGER trg_bloco_nao_some_todo
BEFORE DELETE ON session_blocks
WHEN (SELECT count(*) FROM session_blocks b
       WHERE b.session_id = OLD.session_id) = 1
 AND (SELECT formato FROM sessions WHERE id = OLD.session_id) = 'dois_blocos'
BEGIN
    SELECT RAISE(ABORT, 'apagar o ultimo bloco de uma sessao dois_blocos a deixaria declarada como tratamento e medida como controle');
END;

-- A missão ocupa o lugar do grammatik: uma sessão não pode ter os dois
-- blocos do meio ao mesmo tempo, senão a comparação drill×missão vira
-- drill+missão×nada (o mesmo argumento do §2.1 de PROPOSTA-MISSAO-TBLT.md,
-- aplicado ao schema em vez de só ao texto).
CREATE TRIGGER trg_bloco_mission_ou_grammatik_nao_ambos
BEFORE INSERT ON session_blocks
WHEN NEW.kind IN ('grammatik', 'mission')
 AND EXISTS (SELECT 1 FROM session_blocks b
              WHERE b.session_id = NEW.session_id
                AND b.kind IN ('grammatik', 'mission')
                AND b.kind <> NEW.kind)
BEGIN
    SELECT RAISE(ABORT, 'sessao ja tem um bloco do OUTRO tipo (grammatik/mission) — a missao ocupa o LUGAR do drill, os dois juntos misturariam a comparacao');
END;

-- ------------------------------------------------------- session_missions
-- Mirror simplificado de session_tasks. Ver o cabeçalho desta migration
-- para o porquê da simplicidade.
CREATE TABLE session_missions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    block_id      INTEGER REFERENCES session_blocks(id),
    scenario_id   INTEGER NOT NULL REFERENCES mission_scenarios(id),
    idx           INTEGER NOT NULL CHECK (idx >= 1),
    turn_atingido INTEGER NOT NULL,
    texto_de      TEXT    NOT NULL CHECK (texto_de <> ''),
    created_at    TEXT    NOT NULL,
    UNIQUE (session_id, idx)
);
CREATE INDEX idx_smissions_sess ON session_missions(session_id);

-- NÃO grava `formato_versoes` aqui. O bump de `FORMATO_VERSAO["dois_blocos"]`
-- (4 -> 5) e a linha do changelog que o descreve são do Bloco 9 — só lá a
-- história inteira dos blocos 5-8 está pronta para ser resumida numa frase
-- só. `trg_versao_precisa_estar_no_changelog` não se importa com a ordem:
-- ele só verifica no INSERT de uma sessão, e nenhuma sessão roda até o
-- Bloco 9 (STOP POINT B).
