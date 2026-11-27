-- Fase 6, bloco 15 — a legenda ao vivo vira INTERRUPTOR, e o banco continua
-- recusando o que sempre recusou.
--
-- ===========================================================================
-- Duas colunas porque são duas perguntas
-- ===========================================================================
-- A migration 0033 criou `sessions.legenda_ao_vivo` e um trigger que recusa
-- mudá-la depois que a sessão começou, com este argumento:
--
--     «legenda_ao_vivo e a condicao em que a sessao foi medida, nao um
--      atributo editavel: mudar depois reescreveria o que a sessao mediu»
--
-- O argumento continua inteiro, e o trigger fica INTACTO. O que ele protege é
-- **o que foi declarado no início**. O interruptor pergunta outra coisa —
-- **o que aconteceu durante** —, e a resposta a essa segunda pergunta não cabe
-- num booleano imutável: cabe em spans.
--
--   `legenda_ao_vivo`  -> a condição declarada. Imutável. Entra na identidade.
--   `legenda_estado`   -> off | on | mista. DERIVADO dos spans. Entra também.
--
-- `mista` nunca colapsa em `on`, pelo mesmo motivo que `desconhecida` nunca
-- virou `ancorado` no F6.1: dois estados fariam «legendada» e «legendada em
-- parte» sairem iguais, e a segunda não é comparável com nenhuma das duas.
--
-- ===========================================================================
-- Por que isto NÃO sobe `formato_versao`
-- ===========================================================================
-- `FORMATO_VERSAO` é literal por nome de formato (`runner.py`), não é hash de
-- configuração — e a razão está escrita na 0028, que cita a legenda pelo nome
-- como exemplo do que um hash bumparia por engano. A legenda não muda uma
-- palavra do prompt da tutora: ela muda o que o **Bruno** vê. É dimensão
-- ORTOGONAL ao formato.
--
-- A consequência é a que protege o braço: comparar duas sessões passa a exigir
-- **as duas coisas iguais**, mesmo `formato_versao` E mesmo `legenda_estado`.
-- As 13 sessões existentes não têm span nenhum, logo saem todas `off`, logo
-- `dois_blocos/v3` continua sendo UMA célula com n=4. A primeira sessão com
-- legenda ligada abre uma célula nova com n=1, e a tela diz isso em vez de
-- somar.
--
-- ===========================================================================
-- Quem escreve
-- ===========================================================================
-- **O processo da sessão, e só ele.** A GUI escreve um arquivo de controle no
-- diretório da sessão (`legenda.control`) e nada mais — a conexão dela leva
-- `PRAGMA query_only = ON`, e a única escrita declarada continua sendo o
-- perfil. Um span gravado pelo navegador seria o relógio do browser dentro da
-- medição da sessão.

PRAGMA foreign_keys = ON;

CREATE TABLE session_legend_spans (
    id           INTEGER PRIMARY KEY,
    session_id   INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,

    -- Relógio da SESSÃO (ms desde o t0), como `session_blocks` e
    -- `vad_segments`. Não é o relógio de áudio do `ContagemDeAudio`: aquele é
    -- por fala e é zerado a cada interrupção, então não serve de eixo.
    t_start_ms   INTEGER NOT NULL CHECK (t_start_ms >= 0),
    -- NULL = ainda aberto, como em `session_blocks`. Um span que continua
    -- aberto no fim é fechado com `fechado_por = 'fim_da_sessao'`; um que
    -- ficou aberto porque a GUI morreu continua NULL, porque foi isso que
    -- aconteceu e inventar um instante seria fabricar dado.
    t_end_ms     INTEGER CHECK (t_end_ms IS NULL OR t_end_ms >= t_start_ms),

    -- De onde veio o acionamento. `cli` é a sessão que nasceu com `--legenda`
    -- e abre span em t=0; `gui` é o interruptor.
    origem       TEXT NOT NULL DEFAULT 'gui'
                 CHECK (origem IN ('cli', 'gui')),
    -- Como fechou. «Ele desligou» e «acabou ligada» não podem ser o mesmo
    -- dado: o primeiro é escolha dele, o segundo é o fim da sessão passando
    -- por cima. NULL enquanto aberto.
    fechado_por  TEXT CHECK (fechado_por IN ('gui', 'fim_da_sessao')),

    created_at   TEXT NOT NULL
);

CREATE INDEX idx_legend_spans_sess
    ON session_legend_spans (session_id, t_start_ms);

-- ------------------------------------------------------ o estado derivado
-- Uma VIEW, não uma coluna materializada — e este é um desvio declarado do
-- enunciado, que pedia «refeito no fim da sessão como as derivadas do F6.1».
-- O F6.1 materializa porque a ancoragem é cara de computar; aqui é um MIN/MAX
-- sobre spans. Derivada materializada que ninguém refez é a 4ª baixa do F5.14
-- outra vez (`lt_matches` apontando para texto que mudou). Uma view não pode
-- ficar defasada.
--
-- A regra dos três estados:
--   zero spans                                  -> off
--   um span que cobre a sessão inteira          -> on
--   qualquer outra coisa                        -> mista
--
-- «Cobre a sessão inteira» é: começa em 0 e não fecha antes do fim conhecido.
-- Sessão sem `duration_s` (ainda rodando, ou abortada antes de gravar) com
-- span aberto conta como coberta: o span está aberto, e é o que se sabe.
CREATE VIEW v_legenda_estado AS
SELECT s.id AS session_id,
       s.legenda_ao_vivo AS legenda_condicao,
       (SELECT count(*) FROM session_legend_spans sp
         WHERE sp.session_id = s.id) AS n_spans,
       CASE
         WHEN NOT EXISTS (SELECT 1 FROM session_legend_spans sp
                           WHERE sp.session_id = s.id) THEN 'off'
         WHEN EXISTS (
              SELECT 1 FROM session_legend_spans sp
               WHERE sp.session_id = s.id
                 AND sp.t_start_ms = 0
                 AND (sp.t_end_ms IS NULL
                      OR s.duration_s IS NULL
                      OR sp.t_end_ms >= s.duration_s * 1000)) THEN 'on'
         ELSE 'mista'
       END AS legenda_estado,
       -- Quanto tempo a legenda esteve na tela. Span aberto não é somado: o
       -- fim dele não é conhecido, e somar até o fim da sessão seria inventar.
       (SELECT coalesce(sum(sp.t_end_ms - sp.t_start_ms), 0)
          FROM session_legend_spans sp
         WHERE sp.session_id = s.id AND sp.t_end_ms IS NOT NULL)
           AS ms_com_legenda,
       (SELECT count(*) FROM session_legend_spans sp
         WHERE sp.session_id = s.id AND sp.t_end_ms IS NULL)
           AS n_spans_abertos,
       'off/on/mista sai dos spans de `session_legend_spans`, nunca da mao. '
       || '`mista` NAO e `on`: uma sessao em que a legenda esteve ligada parte '
       || 'do tempo nao e comparavel nem com uma legendada nem com uma sem '
       || 'legenda, e somar as tres seria a media de tres condicoes. '
       || '`legenda_condicao` e outra coluna e outra pergunta: e o que foi '
       || 'DECLARADO no inicio, e o trigger da 0033 continua recusando muda-la.'
           AS legenda
  FROM sessions s;

-- ------------------------------------- a identidade de condição, recomposta
-- Igual à 0033 em tudo, menos no `formato_completo`: o sufixo passa a vir do
-- estado derivado e não do booleano. `off` não põe sufixo — as 13 sessões
-- existentes continuam escrevendo `dois_blocos/v3` e `livre/v1`, exatamente
-- como hoje, e nenhum braço muda de tamanho por causa desta migration.
DROP VIEW v_experimento;
CREATE VIEW v_experimento AS
SELECT s.id AS session_id, s.started_at, s.status, s.duration_s,
       s.formato, s.formato_versao, s.legenda_ao_vivo,
       le.legenda_estado,
       s.formato || '/v' || s.formato_versao
                 || CASE le.legenda_estado
                      WHEN 'on' THEN '+legenda'
                      WHEN 'mista' THEN '+legenda_mista'
                      ELSE '' END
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
  FROM sessions s
  JOIN v_legenda_estado le ON le.session_id = s.id;

-- ---------------------------------------------------- a coerência das duas
-- Uma sessão declarada COM legenda que não tenha span nenhum é um fio
-- desconectado: o `--legenda` ligou a impressão e ninguém gravou o span. Isto
-- não é `CHECK` (a linha da sessão nasce antes do primeiro span), é uma view
-- de auditoria — e o pré-voo a lê.
CREATE VIEW v_legenda_incoerente AS
SELECT le.session_id, le.legenda_condicao, le.legenda_estado, le.n_spans,
       CASE
         WHEN le.legenda_condicao = 1 AND le.legenda_estado = 'off'
              THEN 'declarada COM legenda e sem span nenhum: o --legenda imprimiu e ninguem gravou o span'
         WHEN le.legenda_condicao = 0 AND le.legenda_estado = 'on'
              THEN 'declarada SEM legenda e legendada o tempo todo: a condicao declarada nao descreve a sessao'
       END AS motivo
  FROM v_legenda_estado le
 WHERE (le.legenda_condicao = 1 AND le.legenda_estado = 'off')
    OR (le.legenda_condicao = 0 AND le.legenda_estado = 'on');
