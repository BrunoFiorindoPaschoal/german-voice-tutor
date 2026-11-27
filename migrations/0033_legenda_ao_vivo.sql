-- Fase 5, bloco 7 — a legenda ao vivo, e por que ela nasce DESLIGADA.
--
-- ===========================================================================
-- A ordem do enunciado é a decisão inteira: transcript PRIMEIRO
-- ===========================================================================
-- O que o Bruno quer resolver é «o que foi mesmo que ela disse?», e isso tem
-- duas soluções com custos muito diferentes:
--
-- 1. `tutor session transcript <id>`, depois da sessão. Custo: um comando de
--    leitura. Risco para a medida: **zero**.
-- 2. legenda na tela durante a conversa. Custo: nenhum código de áudio — mas
--    muda o que a sessão MEDE. Ler alemão enquanto se fala é outra tarefa: a
--    produção deixa de ser oral e passa a ser leitura assistida, e `vivos`
--    conta a palavra do mesmo jeito.
--
-- Por isso a legenda existe, nasce desligada, e quando é ligada **entra na
-- versão de formato** (C-F5-2): uma sessão com legenda não entra na mesma
-- média que uma sem. É a mesma regra do `latency compare` — configuração
-- diferente, número incomparável.
--
-- E `legenda_ao_vivo` é gravado por sessão, não inferido do código: a flag é de
-- linha de comando e muda a cada execução. Inferir depois qual sessão teve
-- legenda seria adivinhar.

PRAGMA foreign_keys = ON;

ALTER TABLE sessions ADD COLUMN legenda_ao_vivo INTEGER NOT NULL DEFAULT 0
    CHECK (legenda_ao_vivo IN (0, 1));

-- As nove sessões existentes rodaram sem legenda porque a legenda não existia.
-- Isto não é backfill por suposição: é a única leitura possível de um recurso
-- que nasce nesta migration.
UPDATE sessions SET legenda_ao_vivo = 0;

-- Imutável pelo mesmo motivo que `formato_versao`: mudar depois reescreveria a
-- condição sob a qual a sessão foi medida.
CREATE TRIGGER trg_legenda_e_imutavel
BEFORE UPDATE OF legenda_ao_vivo ON sessions
WHEN NEW.legenda_ao_vivo <> OLD.legenda_ao_vivo
BEGIN
    SELECT RAISE(ABORT, 'legenda_ao_vivo e a condicao em que a sessao foi medida, nao um atributo editavel: mudar depois reescreveria o que a sessao mediu');
END;

-- ------------------------------------------- a legenda entra na versão (C-F5-2)
DROP VIEW v_experimento;
CREATE VIEW v_experimento AS
SELECT s.id AS session_id, s.started_at, s.status, s.duration_s,
       s.formato, s.formato_versao, s.legenda_ao_vivo,
       -- C-F5-2: a legenda faz parte da identidade do formato. Duas sessões
       -- `dois_blocos/v3` com legendas diferentes NÃO são a mesma configuração,
       -- e `exigir_versao_unica` recusa agregá-las sem ressalva explícita.
       s.formato || '/v' || s.formato_versao
                 || CASE WHEN s.legenda_ao_vivo = 1 THEN '+legenda' ELSE '' END
           AS formato_completo,
       (SELECT count(*) FROM session_blocks b WHERE b.session_id = s.id)
           AS n_blocos,
       (SELECT count(*) FROM session_turns t
         WHERE t.session_id = s.id AND t.speaker = 'user') AS n_turnos_bruno,
       CASE
         WHEN s.formato = 'dois_blocos'
          AND NOT EXISTS (SELECT 1 FROM session_blocks b WHERE b.session_id = s.id)
              THEN 'declarado_sem_blocos'
         WHEN (SELECT count(*) FROM session_turns t
                WHERE t.session_id = s.id AND t.speaker = 'user') < 5
              THEN 'instrumentacao_incompleta'
         WHEN s.formato = 'dois_blocos' THEN 'tratamento'
         ELSE 'controle'
       END AS braco,
       CASE
         WHEN s.formato = 'dois_blocos'
          AND NOT EXISTS (SELECT 1 FROM session_blocks b WHERE b.session_id = s.id)
              THEN 'sessao declarada dois_blocos sem nenhum session_blocks: o numero dela sairia igual ao do controle e pareceria resultado do tratamento'
         WHEN (SELECT count(*) FROM session_turns t
                WHERE t.session_id = s.id AND t.speaker = 'user') < 5
              THEN 'menos de 5 turnos de usuario gravados: mede a instrumentacao daquele dia, nao o formato'
       END AS motivo_excluida,
       (SELECT v.mudou FROM formato_versoes v
         WHERE v.formato = s.formato AND v.versao = s.formato_versao) AS mudou,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'experimento_dois_blocos')
           AS legenda
  FROM sessions s;

-- ------------------------------------------------------------ o transcript
-- Uma linha por turno, com o corte de barge-in visível. `texto_nao_falado` é
-- o que a tutora ia dizer e não disse: sem ele ao lado, um turno truncado é
-- indistinguível de um bug de transcrição — e foi assim que o C-F3-7 nasceu.
CREATE VIEW v_transcript AS
SELECT t.session_id, t.idx, t.speaker,
       t.text_live,                      -- ALEMÃO: C-F4-4 vale
       n_palavras(t.text_live) AS n_palavras,
       t.started_ms, t.ended_ms,
       t.interrompida,
       t.texto_nao_falado,               -- ALEMÃO: C-F4-4 vale
       n_palavras(t.texto_nao_falado) AS n_palavras_nao_faladas,
       t.audio_reproduzido_ms, t.audio_recebido_ms,
       (SELECT b.kind FROM session_blocks b
         WHERE b.session_id = t.session_id
           AND t.started_ms >= b.t_start_ms
           AND (b.t_end_ms IS NULL OR t.started_ms <= b.t_end_ms)
         ORDER BY b.t_start_ms LIMIT 1) AS bloco
  FROM session_turns t;
