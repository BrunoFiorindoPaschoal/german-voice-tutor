-- F5.20 — a resposta não pode ser atribuída a quem não a recebeu.
--
-- ### O que a auditoria à mão da sessão 10 achou
--
-- Os dados de `session_tasks` da sessão 10 são os primeiros da história do
-- projeto e nasceram com uma linha contaminada. Turno a turno:
--
--   29 tutora  Aufgabe 4: kaufen / bei / der / Bäcker / frisch / Brötchen
--   30 tutora  Richtig: Ich kaufe bei dem Bäcker frische Brötchen.
--              Aufgabe 5: sprechen / über / das / Problem / mit / der / Kollege
--   31 Bruno   bei den Bäcker frischen Brötchen
--   32 Bruno   Ich spreche über das Probleme mit der Kollege.
--
-- O turno 31 é a resposta da tarefa **4**, atrasada. Ela foi gravada como
-- resposta da tarefa **5**, porque 31 > 30 e a regra posicional só olhava isso.
-- A tarefa 5 ficou com a resposta de outra pergunta; a real (turno 32) sumiu.
-- O mesmo aconteceu na tarefa 9: fechada com «Korrekt.» no turno 45, respondida
-- no 46 — e a tutora disse «Korrekt» sobre coisa nenhuma.
--
-- ### O que dá para saber sem julgar alemão
--
-- Dizer que o turno 31 «responde a 4 e não a 5» é ler o conteúdo, e ler o
-- conteúdo é juízo sobre a língua, que não mora neste caminho. O que é
-- mecânico é outra coisa: **a tarefa 4 foi fechada sem que o Bruno tivesse
-- falado desde que ela foi emitida.** Não houve turno dele entre a emissão (29)
-- e o fechamento (30). Isso é verificável contando turnos, e tem nome:
-- `fechada_antes_da_resposta`.
--
-- E a consequência é igualmente mecânica: quando isso acontece, o primeiro
-- turno do Bruno depois do fechamento é **ambíguo** — pode ser a resposta
-- atrasada da tarefa fechada ou a da recém-aberta. Daqui os dois são
-- indistinguíveis. Então ele não é atribuído a ninguém, e o não-atribuir é
-- contado (`resposta_ambigua`).
--
-- É a direção de erro declarada no topo do `pos.py`: falhar em medir, nunca
-- medir errado. E é a diferença que mais importa neste bloco — «o Bruno ficou
-- calado» e «a tutora não esperou» são o aluno e o desenho, dois consertos
-- diferentes que o `sem_resposta` de antes tornava o mesmo número.
--
-- ### Por que a tabela é reconstruída
--
-- `motivo_sem_acerto` tem CHECK de dois valores e o sqlite não altera CHECK. A
-- alternativa era uma segunda coluna de motivo ao lado da primeira, e duas
-- colunas para «por que não sei se acertou» é a definição em dobro que o
-- `n_palavras` existe para evitar. Reconstruir 10 linhas é mais barato.

-- Sem `PRAGMA foreign_keys = OFF` aqui, e a ausência é deliberada: o
-- `db.migrate` roda cada arquivo dentro de um `with con:`, e esse pragma é
-- **no-op dentro de transação**. Escrevê-lo daria a impressão de uma proteção
-- que não existe, que é o mesmo defeito que esta migration conserta. Ele não é
-- necessário: nada referencia `session_tasks`, então derrubá-la e renomear a
-- nova por cima não deixa referência pendurada.

-- As views saem PRIMEIRO. `ALTER TABLE ... RENAME` reanalisa o schema inteiro,
-- e uma view que ainda aponte para a tabela recém-derrubada aborta a migration
-- no meio — com o `executescript` já tendo dado commit no que veio antes. Foi
-- o que aconteceu na primeira tentativa contra o banco real, e a mensagem
-- («error in view v_tarefas: no such table») não diz nada sobre a ordem.
DROP VIEW IF EXISTS v_tarefas;
DROP VIEW IF EXISTS v_orcamento_de_tarefas;

CREATE TABLE session_tasks_novo (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    block_id      INTEGER REFERENCES session_blocks(id),
    idx           INTEGER NOT NULL CHECK (idx >= 1),
    turn_emitida  INTEGER NOT NULL,
    turn_ultima_emissao INTEGER,
    reemissoes    INTEGER NOT NULL DEFAULT 0,
    -- O turno em que a tutora fechou o item («Richtig: …» ou «Korrekt.»).
    -- Sem ele não dá para perguntar se o Bruno falou ANTES do fechamento, que é
    -- a pergunta inteira desta migration.
    turn_fechamento INTEGER,
    prompt_de     TEXT    NOT NULL CHECK (prompt_de <> ''),
    turn_resposta INTEGER,
    resposta_de   TEXT,
    forma_certa_de TEXT,
    acertou       INTEGER CHECK (acertou IS NULL OR acertou IN (0, 1)),
    -- Por que `acertou` é NULL. Quatro motivos, e cada um manda consertar coisa
    -- diferente:
    --   sem_resposta              o Bruno ficou calado e ela esperou
    --   fechada_antes_da_resposta ela não esperou — desenho, não aluno
    --   resposta_ambigua          havia turno dele, mas podia ser da tarefa
    --                             anterior, fechada às cegas
    --   sem_forma_certa           ela nunca fechou o item
    motivo_sem_acerto TEXT CHECK (motivo_sem_acerto IS NULL OR motivo_sem_acerto
                                  IN ('sem_resposta', 'sem_forma_certa',
                                      'fechada_antes_da_resposta',
                                      'resposta_ambigua')),
    fechamento    TEXT CHECK (fechamento IS NULL OR fechamento IN ('richtig',
                                                                   'korrekt')),
    created_at    TEXT NOT NULL,
    UNIQUE (session_id, block_id, idx),
    CHECK ((acertou IS NULL) = (motivo_sem_acerto IS NOT NULL))
);

INSERT INTO session_tasks_novo
    (id, session_id, block_id, idx, turn_emitida, turn_ultima_emissao,
     reemissoes, prompt_de, turn_resposta, resposta_de, forma_certa_de,
     acertou, motivo_sem_acerto, fechamento, created_at)
SELECT id, session_id, block_id, idx, turn_emitida, turn_ultima_emissao,
       reemissoes, prompt_de, turn_resposta, resposta_de, forma_certa_de,
       acertou, motivo_sem_acerto, fechamento, created_at
  FROM session_tasks;

DROP TABLE session_tasks;
ALTER TABLE session_tasks_novo RENAME TO session_tasks;
CREATE INDEX idx_stasks_sess ON session_tasks(session_id, idx);

-- ==================================================================== gatilho
-- A regra que o `pos.py` já seguia e o banco não exigia. Código que segue uma
-- regra e banco que não a exige é a regra durando até a próxima reescrita — e a
-- reescrita que criou o defeito desta migration foi a de anteontem.
--
-- Não é o mesmo que o defeito acima: este barra o caso grosseiro (resposta
-- ANTES de a tarefa ser emitida). O caso fino — resposta depois da emissão mas
-- pertencente à tarefa anterior — não é decidível em SQL, e por isso a defesa
-- contra ele é o `resposta_ambigua`, não um gatilho.
CREATE TRIGGER trg_tarefa_resposta_nao_retroativa_ins
BEFORE INSERT ON session_tasks
WHEN NEW.turn_resposta IS NOT NULL
 AND NEW.turn_resposta <= coalesce(NEW.turn_ultima_emissao, NEW.turn_emitida)
BEGIN
    SELECT raise(ABORT, 'resposta anterior à emissão da tarefa: o turno do Bruno não pode ser resposta de pergunta que ainda não foi feita');
END;

CREATE TRIGGER trg_tarefa_resposta_nao_retroativa_upd
BEFORE UPDATE ON session_tasks
WHEN NEW.turn_resposta IS NOT NULL
 AND NEW.turn_resposta <= coalesce(NEW.turn_ultima_emissao, NEW.turn_emitida)
BEGIN
    SELECT raise(ABORT, 'resposta anterior à emissão da tarefa: o turno do Bruno não pode ser resposta de pergunta que ainda não foi feita');
END;

-- ====================================================================== views
CREATE VIEW v_tarefas AS
SELECT t.session_id, t.block_id, b.kind, b.category, t.idx,
       t.turn_emitida, t.turn_ultima_emissao, t.reemissoes, t.turn_fechamento,
       t.prompt_de, t.turn_resposta, t.resposta_de,
       t.forma_certa_de, t.acertou, t.motivo_sem_acerto,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'tarefas_do_bloco') AS legenda
  FROM session_tasks t
  LEFT JOIN session_blocks b ON b.id = t.block_id;

CREATE VIEW v_orcamento_de_tarefas AS
SELECT b.session_id,
       b.id AS block_id,
       b.category,
       b.tarefas_alvo,
       count(t.id) AS n_emitidas,
       coalesce(sum(CASE WHEN t.fechamento IS NOT NULL THEN 1 ELSE 0 END), 0)
           AS n_fechadas,
       coalesce(sum(CASE WHEN t.id IS NOT NULL AND t.fechamento IS NULL
                         THEN 1 ELSE 0 END), 0) AS n_sem_fechamento,
       coalesce(sum(CASE WHEN t.motivo_sem_acerto = 'sem_resposta'
                         THEN 1 ELSE 0 END), 0) AS n_sem_resposta,
       -- F5.20. O número que separa o aluno do desenho. Na sessão 10 ele é 2 de
       -- 10, e nenhum dos dois é o Bruno calado: nas duas vezes ele respondeu
       -- no turno seguinte ao fechamento.
       coalesce(sum(CASE WHEN t.motivo_sem_acerto = 'fechada_antes_da_resposta'
                         THEN 1 ELSE 0 END), 0) AS n_fechada_antes_da_resposta,
       -- E o preço disso na tarefa SEGUINTE: um turno que existe e não pode ser
       -- atribuído. Zero aqui não quer dizer que ninguém se perdeu; quer dizer
       -- que ninguém foi fechado às cegas.
       coalesce(sum(CASE WHEN t.motivo_sem_acerto = 'resposta_ambigua'
                         THEN 1 ELSE 0 END), 0) AS n_resposta_ambigua,
       coalesce(sum(CASE WHEN t.acertou = 0 THEN 1 ELSE 0 END), 0) AS n_erradas,
       coalesce(sum(CASE WHEN t.reemissoes > 0 THEN 1 ELSE 0 END), 0)
           AS n_reemitidas,
       coalesce(sum(t.reemissoes), 0) AS n_reemissoes,
       CASE WHEN b.tarefas_alvo > 0
            THEN 100.0 * count(t.id) / b.tarefas_alvo
       END AS pct_do_orcamento,
       CASE WHEN b.tarefas_alvo IS NULL THEN 'bloco_sem_orcamento' END
           AS motivo_sem_pct,
       b.fronteira,
       (b.t_end_ms - b.t_start_ms) AS janela_ms,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'orcamento_de_tarefas')
           AS legenda
  FROM session_blocks b
  LEFT JOIN session_tasks t ON t.block_id = b.id
 WHERE b.kind = 'grammatik'
 GROUP BY b.id;
