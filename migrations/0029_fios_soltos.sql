-- Fase 5, bloco 3 — os fios soltos. Cada item aqui é dado que a sessão 10
-- perderia se ele não existisse. Zero API.
--
-- ===========================================================================
-- 3.1 — `ended_by` e `summary_de`: calculados, entregues, e nunca lidos
-- ===========================================================================
-- `estado["ended_by"]` é escrito em quatro pontos de `live_backend.py`
-- (`:340`, `:351`, `:538`, `:542`) e chega inteiro ao `ConversationRecord`
-- (`interfaces.py:167`). `persist.finish_session` grava `duration_s`,
-- `audio_path` e `transcript_path`, e mais nada.
--
-- Consequência medida: **não dá para saber por que a sessão 9 terminou.** Ela
-- está `completed` com `abort_reason` NULL, o que elimina C/C'/C" (as três
-- levariam a `aborted`) e deixa três candidatas — A (`end_session`), B (Ctrl+C)
-- e D/E (fim normal do pipeline) — que deixam o banco **byte a byte idêntico**.
--
-- O quarto valor `pipeline_end` existe porque hoje o default de inicialização
-- (`"interrupt"`) **mente por omissão**: D e E saem indistinguíveis de B de
-- dentro do processo. Com o handler `on_pipeline_finished` elas passam a ter
-- nome próprio.
--
-- Backfill das 9 sessões: **NULL**. Não é preguiça — é o que se sabe. Inventar
-- `interrupt` para a 9 seria gravar como fato uma das três indistinguíveis.
--
-- ===========================================================================
-- 3.2 — o item H, que vira o nº 12 do placar de falha silenciosa
-- ===========================================================================
-- > **12. Um erro fatal que vira `warning` e deixa o loop rodando com o
-- > websocket morto.**
--
-- O websocket da Live cai, o serviço reconecta até `MAX_CONSECUTIVE_FAILURES`
-- = 3, e então chama `push_error(...)` **sem `fatal=True`** (`llm.py:1378`;
-- o default é `fatal=False` em `frame_processor.py:681`). O worker faz
-- `logger.warning` e o laço de recepção dá `break` — e o **pipeline continua
-- vivo**, com a conexão morta. A sessão só acaba por Ctrl+C, e nada no banco
-- registra que houve erro nenhum.
--
-- O conserto NÃO é patch no wheel: `PipelineWorker` já expõe
-- `on_pipeline_error`, que dispara para ErrorFrame fatal E não fatal
-- (`worker.py:1150-1157`). Contamos os dois, separados, e gravamos.
--
-- **A decisão de encerrar a sessão sozinho NÃO foi tomada aqui** — está como
-- opção com custo, em `live_backend.ENCERRAR_EM_ERRO_NAO_FATAL`, hoje `False`.
-- O custo de `True`: mata uma sessão que ia se recuperar (o serviço reconecta
-- sozinho antes das 3 falhas, e isso não é raro). O custo de `False`: uma
-- sessão pode seguir 20 min com o websocket morto. Hoje o segundo é preferido
-- porque agora ele é VISÍVEL, e antes não era.
--
-- ===========================================================================
-- 3.3 — barge-in: dois números onde hoje há zero
-- ===========================================================================
-- `interrompida = 1` em **0 dos 310 turnos** das 9 sessões, e
-- `TranscriptCollector.barge_ins` vive só em memória. Não dá para distinguir
-- «não houve barge-in» de «o corte não disparou»: `interromper()` devolve
-- `None` quando não há fala aberta e esse `None` não é contado em lugar nenhum.
--
-- Dois números, e a diferença entre eles é a resposta:
--   `barge_in_vistos`    — InterruptionFrames que chegaram ao tap;
--   `barge_in_efetivos`  — os que acharam fala da tutora aberta e cortaram.
--
-- ===========================================================================
-- 3.5 — `session_tasks`
-- ===========================================================================
-- DDL do relatório, com o acréscimo de `forma_certa_de` e `acertou`, e com uma
-- coluna que o relatório não previa: `motivo_sem_acerto`.
--
-- **`acertou` é NULL com muito mais frequência do que 0 ou 1, e isso é honesto.**
-- Decidir se uma resposta em alemão está certa é juízo sobre a língua, e juízo
-- sobre a língua é do avaliador, que custa API. O que se deriva sem API:
--
--   - a tutora deu a forma correta → ele errou   (`acertou = 0`);
--   - a tutora NÃO deu             → indecidível (`acertou = NULL`,
--     `motivo_sem_acerto = 'sem_forma_certa'`).
--
-- Na sessão 9 isso daria 4 zeros e 1 NULL — e o NULL é exatamente o item
-- `Frage`, que nunca recebeu forma correta porque ela emitiu o substantivo
-- seguinte antes de a resposta chegar. **O indecidível É o achado**, não um
-- buraco: é o defeito de ritmo do bloco 5.2 virando contagem.
--
-- Preenchida DEPOIS da sessão, pelo lote pós-sessão (`tutor/session/pos.py`),
-- nunca ao vivo (D-2/D-3).

PRAGMA foreign_keys = ON;

-- ============================================================== 3.1 + 3.2 + 3.3
ALTER TABLE sessions ADD COLUMN ended_by TEXT
    CHECK (ended_by IS NULL OR ended_by IN
           ('end_session', 'interrupt', 'error', 'pipeline_end'));
ALTER TABLE sessions ADD COLUMN summary_de TEXT;

-- Item H. Dois contadores, porque «erro fatal» e «erro que virou warning» são
-- coisas diferentes e a segunda é a que ninguém via.
ALTER TABLE sessions ADD COLUMN n_erros_pipeline INTEGER;
ALTER TABLE sessions ADD COLUMN n_erros_pipeline_fatais INTEGER;
-- O texto do primeiro erro não fatal. Sem ele, o contador diz que houve e não
-- diz o quê, e «houve 1 erro» sem o texto é quase tão mudo quanto o silêncio.
ALTER TABLE sessions ADD COLUMN primeiro_erro_nao_fatal TEXT;

-- Barge-in. NULL nas 9 sessões existentes, e NULL aqui quer dizer NÃO MEDIDO —
-- que é diferente de 0. Essa é a distinção inteira deste item.
ALTER TABLE sessions ADD COLUMN barge_in_vistos INTEGER;
ALTER TABLE sessions ADD COLUMN barge_in_efetivos INTEGER;

-- Backfill: NULL em tudo. É o que se sabe sobre as 9 sessões.
-- (Nenhum UPDATE: a coluna nasce NULL, e isso é o backfill correto.)

-- ================================================================ 3.5 tarefas
CREATE TABLE session_tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    block_id      INTEGER REFERENCES session_blocks(id),
    idx           INTEGER NOT NULL CHECK (idx >= 1),
    turn_emitida  INTEGER NOT NULL,
    prompt_de     TEXT    NOT NULL CHECK (prompt_de <> ''),
    turn_resposta INTEGER,
    resposta_de   TEXT,
    forma_certa_de TEXT,
    acertou       INTEGER CHECK (acertou IS NULL OR acertou IN (0, 1)),
    -- Por que `acertou` é NULL. Sem isto, NULL vira "não sei" sem dizer de que
    -- tipo, e os dois tipos exigem consertos diferentes: `sem_resposta` é o
    -- Bruno calado, `sem_forma_certa` é a tutora não ter fechado o item.
    motivo_sem_acerto TEXT CHECK (motivo_sem_acerto IS NULL OR motivo_sem_acerto
                                  IN ('sem_resposta', 'sem_forma_certa')),
    created_at    TEXT NOT NULL,
    UNIQUE (session_id, block_id, idx),
    -- Acerto declarado sem motivo, ou motivo declarado com acerto: os dois são
    -- estado impossível, e o CHECK é mais barato que descobrir depois.
    CHECK ((acertou IS NULL) = (motivo_sem_acerto IS NOT NULL))
);
CREATE INDEX idx_stasks_sess ON session_tasks(session_id, idx);

-- ==================================================================== views
-- Por que a sessão terminou. Uma linha por sessão, sempre — inclusive as que
-- não sabem, e com a palavra que diz que não sabem.
CREATE VIEW v_sessao_fim AS
SELECT s.id AS session_id, s.started_at, s.status, s.duration_s,
       s.ended_by,
       CASE s.ended_by
         WHEN 'end_session'  THEN 'a tutora encerrou pela ferramenta (criterio de saida cumprido, ou os 25 min do prompt)'
         WHEN 'interrupt'    THEN 'Ctrl+C'
         WHEN 'error'        THEN 'excecao escapou de converse() — a sessao esta aborted'
         WHEN 'pipeline_end' THEN 'o pipeline terminou sozinho: ErrorFrame fatal, EndFrame ou StopFrame chegando ao sink'
         ELSE 'NAO GRAVADO. A sessao rodou antes da migration 0029: ended_by era calculado, entregue no ConversationRecord e nunca lido por persist.py. Tres saidas diferentes deixam o banco identico, e nao ha como decidir entre elas depois.'
       END AS motivo,
       s.summary_de,
       s.n_erros_pipeline, s.n_erros_pipeline_fatais, s.primeiro_erro_nao_fatal,
       s.barge_in_vistos, s.barge_in_efetivos,
       -- O item H, legível: erro não fatal que ninguém viu.
       CASE WHEN s.n_erros_pipeline IS NULL THEN NULL
            ELSE s.n_erros_pipeline - coalesce(s.n_erros_pipeline_fatais, 0)
       END AS n_erros_que_viraram_warning,
       -- A diferença que responde a pergunta do barge-in.
       CASE WHEN s.barge_in_vistos IS NULL THEN NULL
            ELSE s.barge_in_vistos - coalesce(s.barge_in_efetivos, 0)
       END AS barge_in_sem_fala_aberta,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'fim_de_sessao') AS legenda
  FROM sessions s;

-- Tarefas emitidas e o que aconteceu com cada uma. É o denominador que falta a
-- `grammar_blocks.n_erros_depois`: hoje um bloco de 5 tarefas e um de 1 tarefa
-- entram no eixo iguais.
CREATE VIEW v_tarefas AS
SELECT t.session_id, t.block_id, b.kind, b.category, t.idx,
       t.turn_emitida, t.prompt_de, t.turn_resposta, t.resposta_de,
       t.forma_certa_de, t.acertou, t.motivo_sem_acerto,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'tarefas_do_bloco') AS legenda
  FROM session_tasks t
  LEFT JOIN session_blocks b ON b.id = t.block_id;

INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES

('fim_de_sessao', 'v_sessao_fim',
 'sessoes com ended_by gravado — as 9 primeiras nao tem, e sao NULL', 0, 0, 1,
 'ended_by e NULL nas sessoes 1-9 e isso NAO e "terminou normalmente": e NAO GRAVADO. Era calculado em quatro pontos de live_backend.py, entregue no ConversationRecord e nunca lido por persist.py, e tres saidas diferentes (end_session, Ctrl+C, fim do pipeline) deixam o banco byte a byte identico. E o contador de erro de pipeline separa FATAL de NAO FATAL de proposito: o item 12 do placar de falha silenciosa e justamente um erro fatal que vira logger.warning e deixa o pipeline vivo com o websocket morto.',
 'F5.3'),

('tarefas_do_bloco', 'v_tarefas',
 'tarefas emitidas no bloco, contadas por marca literal no turno da tutora', 0, 0, 1,
 'ZERO LINHAS nas sessoes 1-9, e a razao nao e que nao houve tarefa: as 5 tarefas da sessao 9 foram lidas A MAO no transcript, porque o formato so passou a marcar tarefa na Fase 5. A instrumentacao vale da sessao 10 em diante. E `acertou` e NULL com frequencia POR DESENHO: decidir se uma resposta em alemao esta certa e juizo sobre a lingua, que custa API e e do avaliador. Sem API deriva-se so o lado negativo — a tutora deu a forma correta, logo ele errou. `motivo_sem_acerto` diz qual dos dois NULLs e, e sem_forma_certa E O ACHADO: e a tarefa que a tutora nunca fechou.',
 'F5.3');
