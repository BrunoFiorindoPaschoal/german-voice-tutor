-- 0060 — sessão de sandbox NÃO é braço do experimento.
--
-- ## O que muda
--
-- `v_experimento.braco` ganha um terceiro valor de EXCLUSÃO, `sandbox`, e ele é
-- a PRIMEIRA cláusula do CASE — vence as outras duas de propósito.
--
-- ## Por que exclusão, e não mais uma dimensão de `formato_completo`
--
-- A tentação natural é pôr `backend` no sufixo de `formato_completo`, ao lado
-- de `+legenda`. Está errado, e o erro é caro.
--
-- `formato_completo` é a identidade da CONDIÇÃO PEDAGÓGICA — «o que esta sessão
-- mediu». Uma sessão de sandbox não mede condição pedagógica nenhuma: quem fala
-- o alemão do lado do aluno é o aluno simulado, por texto, tentando quebrar as regras do
-- `_METODE` de propósito. Pôr isso no sufixo a tornaria um QUARTO BRAÇO
-- agregável: `exigir_versao_unica` a listaria como mais uma versão a reconciliar,
-- e `formato_versoes` precisaria de uma linha de changelog para uma condição que
-- não é condição.
--
-- E o modo de falha concreto é pior que o estético. `quota.controle`
-- (`tutor/session/quota.py:278`) agrega por `braco`, e uma sessão de sandbox sai
-- `formato='livre'` quando não tem bloco de gramática — ou seja, ela cairia
-- DENTRO do denominador de quota de fala do braço de controle. **O alemão do
-- aluno simulado contado como fala do Bruno.** A quota de fala é o eixo que reprova em
-- 6 de 6 medições e é a base da Proposta TBLT inteira; contaminá-la com o
-- interlocutor errado envenenaria a única série que responde «o drill funciona?».
--
-- ## Por que chavear em `backend`, e não numa coluna nova
--
-- `sessions.backend` já é escrito por `persist.create_session` a partir de
-- `backend.name` (persist.py:58) — não há como esquecer de marcar, porque quem
-- marca é o próprio objeto que conduziu a conversa. Uma coluna `sintetica`
-- dependeria de alguém lembrar de passar `True`, e esquecer seria silêncio.
--
-- ## Isto é no-op comprovável nas sessões existentes
--
-- As 21 sessões reais têm `backend = 'gemini_live'`, então o primeiro WHEN nunca
-- dispara para elas e NENHUM `formato_completo`, `braco` ou `motivo_excluida`
-- muda. `tests/test_experimento.py` afirma isso linha a linha.
--
-- ## Uma view, três consumidores protegidos
--
-- `session experimento` (cli/session.py:1011), `experimento.agregar` /
-- `exigir_versao_unica`, e `quota.controle` passam TODOS por `v_experimento`.
-- Consertar aqui conserta os três de uma vez, que é o oposto de espalhar um
-- filtro por dezenas de lugares e esquecer um — a forma do 11º item do placar.
--
-- ## Por que isto roda também no banco do Bruno
--
-- O isolamento de verdade é de CAMINHO: as sessões de sandbox vivem em
-- `data/sandbox/tutor.db` e o banco dele nunca é aberto para escrita por elas.
-- Esta view é defesa em profundidade ATRÁS daquilo: se uma sessão de sandbox um
-- dia caísse no banco dele — por um script, por uma cópia, por um engano —, a
-- view já saberia excluí-la em vez de somá-la a um braço.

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
         -- PRIMEIRA cláusula de propósito: uma sessão de sandbox sem blocos, ou
         -- com menos de 5 turnos, tem de sair `sandbox` e não
         -- `declarado_sem_blocos`/`instrumentacao_incompleta`. Os outros dois
         -- motivos descrevem uma sessão do Bruno que deu errado; este descreve
         -- uma sessão que nunca foi dele.
         WHEN s.backend <> 'gemini_live' THEN 'sandbox'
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
         WHEN s.backend <> 'gemini_live'
              THEN 'conversa de sandbox: quem falou o alemao do lado do aluno foi o aluno simulado, por texto, sondando as regras de proposito. Nao ha audio bruto do aluno, nao ha vad_segments, e a fala NAO e do Bruno. Contar isto como sessao mediria o assistente, e a quota de fala contaria o alemao dele como fala do Bruno.'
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

-- Nenhuma linha em `formato_versoes` é acrescentada, e isso é o ponto: sandbox
-- não é uma versão de formato. Ela é ausência de braço.
