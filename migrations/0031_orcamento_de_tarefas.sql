-- Fase 5, bloco 5 — o bloco de gramática não virou aula: ele ACABOU.
--
-- ===========================================================================
-- 5.1 — orçamento de tarefas, não de itens
-- ===========================================================================
-- Sessão 9: janela declarada de 0 a 600 000 ms, drill inteiro entre 1,3 s e
-- 66,2 s. Cinco itens, 11 % da janela. Os outros 89 % foram conversa livre
-- rotulada como bloco de gramática — e é dali que saía o 23,8 % que a tela
-- chamava de quota do bloco (bloco 1.2).
--
-- A causa é de desenho e está no prompt: `_TAREFAS_DE` dá de três a cinco
-- itens por categoria, e **a primeira rodada ERA o bloco**. Acabou a lista,
-- acabou o bloco.
--
-- O orçamento passa a ser `orcamento.TAREFAS_ALVO = 10` tarefas emitidas E
-- fechadas, e o tempo vira TETO. A aritmética que descarta o tempo como alvo
-- está inteira em `tutor/planner/orcamento.py`; em uma linha: a faixa medida
-- por tarefa vai de 12,0 s (drill de palavra única, n = 5) a 63,0 s (mediana
-- do ciclo tutora → tutora na conversa livre, n = 7), e nenhum N converte essa
-- faixa em dez minutos — 10 tarefas dão entre 120 s e 630 s.
--
-- ===========================================================================
-- 5.2 — a tarefa que não recebe forma correta é falha do DESENHO
-- ===========================================================================
-- Na sessão 9 a tutora emitia o substantivo seguinte antes de a resposta do
-- anterior chegar, e o primeiro item (`Frage`) nunca recebeu forma correta
-- nenhuma. Isso é RITMO do bloco, não desempenho do aluno.
--
-- `session_tasks` (bloco 3.5) já contava tarefa sem `forma_certa_de`. Faltava
-- distinguir **não fechada** de **fechada com acerto**: a regra 1c nova manda
-- a tutora fechar toda tarefa com «Richtig: …» ou com a palavra «Korrekt.», e
-- `fechamento` guarda qual das duas.
--
-- `fechamento = 'korrekt'` NÃO vira `acertou = 1`. Quem julga alemão é o
-- avaliador (I-1), e «Korrekt.» é a tutora falando ao vivo, que é exatamente o
-- lugar de onde a §2 proíbe tirar contabilidade. Serve para uma coisa só, e é
-- a que o enunciado pediu: **a tarefa foi fechada.**
--
-- ===========================================================================
-- 5.3 — 0 de 5 acertos é resultado sobre a TAREFA
-- ===========================================================================
-- `kollokation`, sessão 9: Frage→*fragen, Antrag→*antragen, Entscheidung→
-- (repetiu a pergunta), Bescheid→*Bescheidenung, Protokoll→*schreiben. Zero.
-- E a autoavaliação dele foi `sicher`.
--
-- Isso NÃO conclui nada sobre o Bruno, e a view existe para que a sessão 10
-- possa dizer alguma coisa: n = 1 bloco, 1 categoria de 17, e a tarefa foi
-- emitida com um ritmo que deixou o primeiro item sem forma correta. Um
-- resultado de 0 % com denominador 5 e instrumentação quebrada é um resultado
-- sobre o instrumento.

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------ o alvo, por bloco
-- Gravado no bloco e não lido da constante: a constante muda, e uma sessão
-- medida com orçamento 10 não pode virar retroativamente uma sessão medida com
-- orçamento 15. NULL = blocos anteriores à 0031, que não tinham orçamento.
ALTER TABLE session_blocks ADD COLUMN tarefas_alvo INTEGER
    CHECK (tarefas_alvo IS NULL OR tarefas_alvo >= 1);

-- --------------------------------------------------- como a tarefa fechou
ALTER TABLE session_tasks ADD COLUMN fechamento TEXT
    CHECK (fechamento IS NULL OR fechamento IN ('richtig', 'korrekt'));

-- ---------------------------------------------------------- o orçamento
-- `FROM session_blocks`, e à esquerda: um bloco que não emitiu tarefa nenhuma
-- precisa aparecer com 0 de 10, e não sumir. Sumir é o 11º item do placar.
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

INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES

('orcamento_de_tarefas', 'v_orcamento_de_tarefas',
 'tarefas_alvo gravado no bloco de gramatica (NULL nas sessoes 1-9)', 0, 0, 1,
 'O bloco da sessao 9 NAO virou aula: ele ACABOU, em 66,2 s de uma janela declarada de 600 000 ms, porque a lista da categoria dava 5 tarefas e a primeira rodada ERA o bloco. O alvo passou a ser 10 TAREFAS e o tempo virou teto, porque o custo medido de uma tarefa vai de 12,0 s (drill de palavra, n=5) a 63,0 s (ciclo da conversa livre, n=7) e nenhum numero de tarefas converte essa faixa em dez minutos. `n_sem_fechamento` e falha de RITMO do bloco, nao do aluno. E `fechamento = korrekt` NAO e acerto: quem julga alemao e o avaliador, e o 0 de 5 da sessao 9 e resultado sobre a tarefa, com n = 1 bloco e 1 categoria de 17.',
 'F5.5');

-- --------------------------------------------------- a versao 2 do formato
INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES
('dois_blocos', 2,
 'Orcamento de TAREFAS (10) no lugar da janela de 10 min, que virou teto; a tutora continua com itens novos ate fechar o orcamento; toda tarefa fecha com «Richtig: …» ou «Korrekt.»; a fronteira do bloco e MARCA anunciada, nao alvo. A sessao 9 rodou na v1 e o numero de tarefas dela (5) nao e comparavel com o de uma sessao v2.',
 '2026-08-08');
