-- F5.26 — o quinto motivo: ele já tinha respondido quando ela emitiu o item.
--
-- ### O que a sessão 11 mostrou, e o 0037 não pegava
--
-- O 0037 defende contra o fechamento às cegas: a tutora fecha uma tarefa sem
-- que o Bruno tenha falado desde a emissão, e o turno seguinte dele fica
-- ambíguo. Na sessão 11 aconteceu outra coisa, e o guarda do 0037 passou por
-- cima dela sem acender nada — porque ali ele TINHA falado.
--
--   59 tutora  864 116 → 867 271  «Korrekt. Aufgabe 8: ausgeglichen.»
--   60 Bruno   864 560            «dem zusammenpassen»
--
-- O turno 60 é a resposta da tarefa **7**, e foi gravado como resposta da
-- **8**. Idem na 9, que recebeu «dämm ausgeglichen» — a resposta da 8. Duas de
-- dez, o mesmo mecanismo do F5.20 por uma porta diferente.
--
-- ### Por que isto é mecânico e não é ler alemão
--
-- Não digo que «dem zusammenpassen responde à 7». Digo o que os carimbos dizem:
-- **o transcript do turno 60 chegou 2 711 ms ANTES de a emissão da tarefa 8
-- terminar.** Como a transcrição de um turno do Bruno só chega depois de ele
-- parar de falar, a fala inteira dele é anterior ao fim da emissão. Uma fala
-- que terminou antes da pergunta acabar não é resposta àquela pergunta.
--
-- O VAD confirma por um caminho independente — ele é observador (D-4) e não
-- participa desta conta, o que é justamente o que faz dele confirmação:
--
--   segmentos 49–50   861 063 → 862 704   (ele fala)
--   emissão da 8      864 116 → 867 271   (ela começa 1,4 s DEPOIS de ele calar)
--
-- ### O que muda, e o que não muda
--
-- Na sessão 10 **nada**: os dez deltas dela são positivos, o menor é +12 955 ms.
-- A auditoria à mão de 2026-08-09 continua valendo linha a linha, e este
-- guarda não reescreve nenhum número dela. Na 11 ele tira duas respostas que
-- não eram respostas — e o lugar delas fica com motivo, não com NULL mudo.
--
-- O turno descartado não é reatribuído a ninguém. Dizer de quem ele é exige ler
-- alemão, e ler alemão não mora neste caminho. É a mesma decisão do 0037.
--
-- ### Por que um motivo NOVO e não `resposta_ambigua`
--
-- Porque mandam consertar coisas diferentes, que é o critério que já separava
-- os quatro. `resposta_ambigua` é «houve fechamento às cegas e o turno seguinte
-- pode ser de dois donos». Este é «a tutora emitiu o item enquanto ele ainda
-- estava respondendo o anterior» — ritmo do bloco, e o conserto é o desenho do
-- turno, não a espera pelo fechamento. Colapsá-los devolveria ao
-- `n_sem_resposta` de antes: um número com dois consertos dentro.
--
-- A tabela é reconstruída pelo mesmo motivo do 0037: o sqlite não altera CHECK.
-- E as views saem PRIMEIRO, pela mesma razão registrada lá — `ALTER TABLE …
-- RENAME` reanalisa o schema inteiro e uma view pendurada aborta a migration no
-- meio, com o `executescript` já tendo dado commit no que veio antes.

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
    turn_fechamento INTEGER,
    prompt_de     TEXT    NOT NULL CHECK (prompt_de <> ''),
    turn_resposta INTEGER,
    resposta_de   TEXT,
    forma_certa_de TEXT,
    acertou       INTEGER CHECK (acertou IS NULL OR acertou IN (0, 1)),
    -- Por que `acertou` é NULL. CINCO motivos, e cada um manda consertar coisa
    -- diferente:
    --   sem_resposta                o Bruno ficou calado e ela esperou
    --   fechada_antes_da_resposta   ela não esperou — desenho, não aluno
    --   resposta_ambigua            havia turno dele, mas podia ser da tarefa
    --                               anterior, fechada às cegas
    --   resposta_anterior_a_emissao a fala dele terminou antes de a emissão
    --                               acabar: era da tarefa anterior (F5.26)
    --   sem_forma_certa             ela nunca fechou o item
    motivo_sem_acerto TEXT CHECK (motivo_sem_acerto IS NULL OR motivo_sem_acerto
                                  IN ('sem_resposta', 'sem_forma_certa',
                                      'fechada_antes_da_resposta',
                                      'resposta_ambigua',
                                      'resposta_anterior_a_emissao')),
    fechamento    TEXT CHECK (fechamento IS NULL OR fechamento IN ('richtig',
                                                                   'korrekt')),
    created_at    TEXT NOT NULL,
    UNIQUE (session_id, block_id, idx),
    CHECK ((acertou IS NULL) = (motivo_sem_acerto IS NOT NULL))
);

INSERT INTO session_tasks_novo
    (id, session_id, block_id, idx, turn_emitida, turn_ultima_emissao,
     reemissoes, turn_fechamento, prompt_de, turn_resposta, resposta_de,
     forma_certa_de, acertou, motivo_sem_acerto, fechamento, created_at)
SELECT id, session_id, block_id, idx, turn_emitida, turn_ultima_emissao,
       reemissoes, turn_fechamento, prompt_de, turn_resposta, resposta_de,
       forma_certa_de, acertou, motivo_sem_acerto, fechamento, created_at
  FROM session_tasks;

DROP TABLE session_tasks;
ALTER TABLE session_tasks_novo RENAME TO session_tasks;
CREATE INDEX idx_stasks_sess ON session_tasks(session_id, idx);

-- Os dois gatilhos do 0037 morreram com a tabela e voltam idênticos. Eles
-- barram o caso grosseiro (resposta ANTES da emissão, por número de turno); o
-- caso fino — dentro da mesma janela de turnos, mas antes pelo relógio — é o
-- que o motivo novo cobre, e não é decidível em SQL porque depende de
-- `session_turns.ended_ms`, que não está nesta linha.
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
       coalesce(sum(CASE WHEN t.motivo_sem_acerto = 'fechada_antes_da_resposta'
                         THEN 1 ELSE 0 END), 0) AS n_fechada_antes_da_resposta,
       coalesce(sum(CASE WHEN t.motivo_sem_acerto = 'resposta_ambigua'
                         THEN 1 ELSE 0 END), 0) AS n_resposta_ambigua,
       -- F5.26. Esta coluna conta a linha que FICOU com o motivo — hoje zero
       -- nas duas sessões, porque nos três casos havia outro turno válido na
       -- janela e a tarefa ficou com ele. O número de candidatos DESCARTADOS
       -- (1 na sessão 10, 2 na 11) é outro, e sai no aviso de `session pos`.
       -- Os dois nomes se parecem e medem coisas diferentes: um é «não sei se
       -- acertou», o outro é «o guarda agiu». Confundi-los aqui seria a
       -- legenda errada dentro do conserto da legenda errada.
       -- O conserto que este motivo pede não é esperar o fechamento: é não
       -- emitir o item seguinte enquanto a resposta do anterior está no ar.
       coalesce(sum(CASE WHEN t.motivo_sem_acerto = 'resposta_anterior_a_emissao'
                         THEN 1 ELSE 0 END), 0) AS n_resposta_anterior,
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
