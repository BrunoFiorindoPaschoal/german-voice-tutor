-- F5.16 — a reemissão de tarefa, achada na primeira sessão que emitiu tarefas.
--
-- ## O que quebrou
--
-- `tutor session pos 10` levantou `IntegrityError: UNIQUE constraint failed:
-- session_tasks.session_id, session_tasks.block_id, session_tasks.idx`. O
-- `idx` é o número que a TUTORA diz (`Aufgabe 3:`), por decisão declarada em
-- `pos.py:49-51`, e o UNIQUE assumia que ela nunca repete um número.
--
-- Ela repete. Na sessão 10, 6 dos 10 itens foram reemitidos — sempre com o
-- texto idêntico, sempre porque o Bruno pediu («Kannst du das wiederholen,
-- bitte?», turnos 22, 36, 42, 47) ou porque a resposta dele ainda não tinha
-- chegado. As 10 tarefas viravam 16 linhas, e a 11ª colidia.
--
-- ## Por que não é «relaxar o UNIQUE»
--
-- Duas linhas para a mesma tarefa contariam o orçamento errado no sentido que
-- absolve o desenho: 16 de 10 tarefas «cumpre» um orçamento que na verdade foi
-- cumprido justo (10 de 10). O UNIQUE fica. O que muda é o extrator, que passa
-- a reconhecer reemissão verbatim como o MESMO evento.
--
-- ## Por que a contagem vira coluna em vez de ficar na mensagem
--
-- «A tutora repetiu 6 de 10 itens» é achado sobre o RITMO do bloco, igual ao
-- `n_sem_fechamento`. Achado que mora só no texto de um relatório envelhece
-- separado do que descreve — é o mecanismo do §1 do handoff. Vira coluna.

ALTER TABLE session_tasks ADD COLUMN reemissoes INTEGER NOT NULL DEFAULT 0;

-- O turno da ÚLTIMA emissão, que é onde a janela de resposta começa. Depois de
-- reemitir, a tutora considera a tarefa aberta: o que o Bruno disse ANTES da
-- reemissão não era a resposta dela. Na sessão 10, a tarefa 1 foi emitida no
-- turno 17 e reemitida no 19; ancorar no 17 gravaria o «Okay.» do turno 18
-- como resposta, e a resposta real (turno 20) sumiria.
ALTER TABLE session_tasks ADD COLUMN turn_ultima_emissao INTEGER;

UPDATE session_tasks SET turn_ultima_emissao = turn_emitida
 WHERE turn_ultima_emissao IS NULL;

DROP VIEW IF EXISTS v_tarefas;
CREATE VIEW v_tarefas AS
SELECT t.session_id, t.block_id, b.kind, b.category, t.idx,
       t.turn_emitida, t.turn_ultima_emissao, t.reemissoes,
       t.prompt_de, t.turn_resposta, t.resposta_de,
       t.forma_certa_de, t.acertou, t.motivo_sem_acerto,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'tarefas_do_bloco') AS legenda
  FROM session_tasks t
  LEFT JOIN session_blocks b ON b.id = t.block_id;

DROP VIEW IF EXISTS v_orcamento_de_tarefas;
CREATE VIEW v_orcamento_de_tarefas AS
SELECT b.session_id,
       b.id AS block_id,
       b.category,
       b.tarefas_alvo,
       count(t.id) AS n_emitidas,
       coalesce(sum(CASE WHEN t.fechamento IS NOT NULL THEN 1 ELSE 0 END), 0)
           AS n_fechadas,
       -- A falha de desenho do 5.2, contável. O `t.id IS NOT NULL` não é
       -- decoração: sem ele, a linha vazia que o LEFT JOIN inventa para um
       -- bloco SEM TAREFA NENHUMA tem `fechamento` NULL e vira «1 tarefa não
       -- fechada» num bloco que não emitiu nada. Zero tarefas com uma tarefa
       -- não fechada — o número mais fácil de acreditar por distração.
       coalesce(sum(CASE WHEN t.id IS NOT NULL AND t.fechamento IS NULL
                         THEN 1 ELSE 0 END), 0) AS n_sem_fechamento,
       coalesce(sum(CASE WHEN t.motivo_sem_acerto = 'sem_resposta'
                         THEN 1 ELSE 0 END), 0) AS n_sem_resposta,
       coalesce(sum(CASE WHEN t.acertou = 0 THEN 1 ELSE 0 END), 0) AS n_erradas,
       -- F5.16. Quantas tarefas a tutora teve de dizer duas vezes ou mais, e
       -- quantas reemissões ao todo. As duas, porque uma tarefa reemitida
       -- quatro vezes e quatro tarefas reemitidas uma vez são ritmos
       -- diferentes com o mesmo total.
       coalesce(sum(CASE WHEN t.reemissoes > 0 THEN 1 ELSE 0 END), 0)
           AS n_reemitidas,
       coalesce(sum(t.reemissoes), 0) AS n_reemissoes,
       -- Sem alvo gravado não há porcentagem de cumprimento: é ausência de
       -- denominador, a mesma distinção da quota e da violação de A.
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
