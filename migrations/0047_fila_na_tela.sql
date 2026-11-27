-- Fase 6, bloco 18 — a fila de cards NA TELA, e só na tela.
--
-- ===========================================================================
-- Por que uma view, e não `SELECT` direto na tabela
-- ===========================================================================
-- C-F4-1: a camada de leitura da UI lê **view**, nunca tabela, e há teste que
-- varre o AST de `tutor/ui/`. A regra não é decorativa — ela é o que impede a
-- tela de reimplementar em SQL a definição de um número que já existe noutro
-- lugar. A fila é lida em pelo menos três lugares (`tutor anki review`, o
-- `push`, e agora a GUI), e é aqui que a definição mora uma vez só.
--
-- ===========================================================================
-- A tela é SOMENTE LEITURA, e a decisão é do Bruno
-- ===========================================================================
-- Aprovar e rejeitar continuam sendo `tutor anki review`, no terminal. Isso foi
-- decidido explicitamente: a GUI mantém `PRAGMA query_only = ON` com **uma**
-- exceção declarada (a edição de perfil), e aprovar um card é escrita.
--
-- O que a tela ganha é o que faltava: ver a fila inteira sem abrir o
-- PowerShell, com o `pal/s` de cada candidato ao lado e o motivo de cada
-- rejeição registrado. O comando de decidir sai escrito na tela, para copiar.
--
-- ===========================================================================
-- `origem_perdida` é o registro de uma baixa, não um aviso novo
-- ===========================================================================
-- `anki_write_queue.origin_id` não tem foreign key, e reavaliar deixou 16 de 16
-- linhas órfãs em 2026-08-08 — inclusive a proveniência da note que foi
-- escrita. A note está intacta; o «por quê» dela é que se perdeu. Desde o F5.13
-- existe `origin_key` (hash dos campos da ORIGEM, não do card), e ela recupera
-- ZERO das 16: os vereditos mudaram junto com os ids, e a mais parecida está a
-- 0,77 de semelhança. Casar a 0,77 seria âncora chutada.
--
-- A coluna existe para que a tela possa dizer isso em vez de desenhar uma fila
-- que parece inteira.

PRAGMA foreign_keys = ON;

CREATE VIEW v_fila_de_cards AS
SELECT q.id,
       q.session_id,
       q.status,
       q.origin_kind,
       q.origin_id,
       q.front,                          -- ALEMÃO: C-F4-4 vale
       q.back,                           -- ALEMÃO: C-F4-4 vale
       q.decision_note,
       q.decided_at,
       q.created_at,
       q.note_id,
       q.written_at,
       (q.origin_key IS NULL) AS sem_chave_de_origem,
       -- A origem ainda existe? Órfã quer dizer que o «por quê» do card se
       -- perdeu numa reavaliação. `origin_kind` decide onde procurar.
       CASE
         WHEN q.origin_kind = 'error_event' AND NOT EXISTS (
              SELECT 1 FROM error_events e WHERE e.id = q.origin_id)
              THEN 1
         ELSE 0
       END AS origem_perdida,
       -- O `pal/s` do segmento em que o erro de origem se apoia. É o número do
       -- gate (corte 3,0), e ele aparece ao lado do candidato porque é PISO e
       -- não garantia: recall 44 %, e mais da metade da contaminação passa.
       (SELECT a.pal_s FROM v_ancoragem_eventos a
         WHERE a.kind = 'error' AND a.event_id = q.origin_id
           AND q.origin_kind = 'error_event') AS pal_s,
       'Fila de CANDIDATOS a card, nao de cards. Esta tela e SOMENTE LEITURA: '
       || 'aprovar e rejeitar continuam sendo `tutor anki review`, no terminal, '
       || 'porque a conexao da GUI e `query_only` e aprovar e escrita. '
       || 'O `pal_s` ao lado e o do gate (corte 3,0) e e PISO, nao garantia: '
       || 'precisao 100 %, recall 44 %, e mais da metade da contaminacao passa '
       || '— quem protege a colecao continua sendo o C-3. `origem_perdida` = 1 '
       || 'quer dizer que o erro que gerou o card nao existe mais: reavaliar '
       || 'deixou 16 de 16 linhas orfas em 2026-08-08, e `religar_origens` '
       || 'recupera ZERO delas, o que esta medido e nao estimado.'
           AS legenda
  FROM anki_write_queue q;
