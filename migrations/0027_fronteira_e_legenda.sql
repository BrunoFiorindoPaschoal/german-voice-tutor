-- Fase 5, bloco 1 — a tela mente hoje, em dois lugares. Conserto dos dois.
--
-- ---------------------------------------------------------------------------
-- 1. A legenda de `v_quota_fala` aponta para o lado ERRADO
-- ---------------------------------------------------------------------------
-- Ela dizia: «o lado do usuário pode subcontar quando há barge-in, então a
-- quota medida é piso do piso».
--
-- Está errada na direção, e o diagnóstico da Fase 5 mostrou por quê em três
-- lugares do código: o corte de barge-in é ASSIMÉTRICO e só existe do lado da
-- tutora. `user_tap` é construído sem `ContagemDeAudio` (`live_backend.py:330`
-- contra `:336`), `add_user` cria o `_Utterance` inteiro sem fragmentos
-- (`processors.py:83-87`), e `interromper()` age só sobre `self._bot_aberto`.
-- A tutora é o DENOMINADOR. Truncar denominador **sobe** a quota.
--
-- E há um número que fecha o argumento: `interrompida = 1` em **0 dos 310
-- turnos** das nove sessões. O caminho de truncagem nunca foi exercido.
--
-- O que de fato subconta o Bruno é outra coisa, e é a que a legenda passa a
-- dizer: `text_live` não é verbatim. Sessão 6, live 264 palavras contra 391 do
-- verbatim do avaliador — razão **1,48**. Nas sessões 7 e 8 a razão é 1,02 e
-- 0,94, ou seja, o sinal **nem sempre é o mesmo**, e é por isso que a legenda
-- nova declara a direção como INCERTA em vez de trocar uma certeza errada por
-- outra.
--
-- Isto é irmão do achado 7 da Fase 4 («uma legenda pode ficar menor que o
-- dado»), e é pior: `LegendaAusente` quebra a página, legenda invertida não
-- quebra nada. Nenhum mecanismo dispara.
--
-- ---------------------------------------------------------------------------
-- 2. A quota do bloco não é a quota do bloco, enquanto a fronteira for ALVO
-- ---------------------------------------------------------------------------
-- Medido na sessão 9: o drill de `kollokation` ocupou **1,3 s a 66,2 s** e
-- emitiu 5 tarefas. O bloco declarado vai de 0 a 600 000 ms. Os 534 s restantes
-- são conversa livre com o rótulo `grammatik` colado, e é ela que enche o
-- número: a view reporta **23,8 %**, a quota do drill de fato é **13,1 %**.
--
-- A fronteira é alvo, não medida (`runner.py:151-156`) — a Live API não emite
-- marca de fim de bloco. Enquanto for alvo, a view **não pode** apresentar o
-- número como quota do bloco.
--
-- A escolha, entre as duas que o enunciado ofereceu: **`pct` vira NULL com
-- motivo**. O precedente é `v_eixo_latencia`, onde a parcela não instrumentada
-- sai como LINHA nomeada com `t_ms` nulo e `medido = 0`, e não como nota de
-- rodapé. E é a mesma distinção que a própria view já faz entre «0 %» e «sem
-- denominador»: ausência de medida não é medida de zero.
--
-- O número cru **não some**: continua em `pct_janela_declarada`, com um nome
-- que diz o que ele é — a quota da janela declarada, que pode conter conversa
-- livre. Guardar em vez de apagar é o mesmo desenho de `texto_nao_falado`.
--
-- ---------------------------------------------------------------------------
-- A fronteira vira MARCA, e a marca é a mais barata que não mexe no loop de voz
-- ---------------------------------------------------------------------------
-- Duas candidatas:
--
--   (a) uma ferramenta `end_block`, irmã de `end_session`. Dá instante exato, e
--       **mexe no loop de voz**: registro de tool, handler, e um caminho novo
--       dentro de `converse`. O enunciado pediu explicitamente a mais barata
--       QUE NÃO MEXE no loop — esta mexe, então perde por construção. E há um
--       precedente contra: não se sabe sequer se `end_session` foi chamada na
--       sessão 9, porque o `ended_by` nunca foi persistido.
--
--   (b) a tutora ANUNCIA a transição com uma frase fixa, e um passo pós-sessão
--       acha o turno. Zero linha no caminho de voz: é uma regra a mais no
--       prompt e um `SELECT` sobre `session_turns` depois. É esta.
--
-- A frase vive em `tutor/session/fronteira.py` (`MARCA_DE`) e é procurada
-- normalizada. Direção do erro, declarada: se o modelo parafrasear, **nada é
-- encontrado** e a fronteira continua `alvo` — logo `pct` continua NULL. O erro
-- possível é falhar em medir, nunca medir a fronteira errada.

PRAGMA foreign_keys = ON;

-- 'alvo'  = o corte de 10 min que `runner.py` grava. NÃO é medida.
-- 'marca' = a tutora anunciou a transição e o turno dela foi localizado.
ALTER TABLE session_blocks ADD COLUMN fronteira TEXT NOT NULL DEFAULT 'alvo'
    CHECK (fronteira IN ('alvo', 'marca'));

-- Qual turno da tutora carregou o anúncio. Fica gravado para que a fronteira
-- seja auditável a olho no transcript, e não só um instante em ms.
ALTER TABLE session_blocks ADD COLUMN marca_turn_idx INTEGER;

-- Os dois blocos da sessão 9 nasceram do alvo de 10 min. O backfill é a
-- verdade, e a verdade é `alvo` — não há anúncio no transcript dela.
UPDATE session_blocks SET fronteira = 'alvo';

-- ========================================================== v_quota_fala
DROP VIEW v_quota_fala;

CREATE VIEW v_quota_fala AS
WITH bloco AS (
    SELECT session_id, kind, category, t_start_ms, t_end_ms, fronteira
      FROM session_blocks
    UNION ALL
    -- O formato livre é um bloco só, e a fronteira dele é a própria sessão —
    -- que É medida (`sessions.duration_s`). Por isso `sessao`, e não `alvo`:
    -- marcar o controle inteiro como não medido esconderia o problema do
    -- tratamento numa nuvem de NULLs e faria o experimento perder os dois lados.
    SELECT s.id, 'livre', NULL, 0, NULL, 'sessao' FROM sessions s
     WHERE NOT EXISTS (SELECT 1 FROM session_blocks b WHERE b.session_id = s.id)
),
somado AS (
    SELECT b.session_id, b.kind, b.category, b.t_start_ms, b.t_end_ms,
           b.fronteira,
           coalesce(sum(CASE WHEN t.speaker = 'user'
                             THEN n_palavras(t.text_live) END), 0) AS palavras_bruno,
           coalesce(sum(CASE WHEN t.speaker = 'tutor'
                             THEN n_palavras(t.text_live) END), 0) AS palavras_tutora
      FROM bloco b
      LEFT JOIN session_turns t
             ON t.session_id = b.session_id
            AND ((t.started_ms IS NULL
                  AND b.t_start_ms = (SELECT min(b2.t_start_ms) FROM bloco b2
                                       WHERE b2.session_id = b.session_id))
                 OR (t.started_ms IS NOT NULL
                     AND t.started_ms >= b.t_start_ms
                     AND (b.t_end_ms IS NULL OR t.started_ms <= b.t_end_ms)))
     GROUP BY b.session_id, b.kind, b.category, b.t_start_ms, b.t_end_ms,
              b.fronteira
)
SELECT session_id, kind, category, t_start_ms, t_end_ms, fronteira,
       palavras_bruno, palavras_tutora,
       palavras_bruno + palavras_tutora AS total,
       -- A quota da JANELA DECLARADA. Sempre calculável, e nomeada pelo que é:
       -- na sessão 9 ela vale 23,8 % e mistura 534 s de conversa livre.
       CASE WHEN palavras_bruno + palavras_tutora > 0
            THEN 100.0 * palavras_bruno / (palavras_bruno + palavras_tutora)
       END AS pct_janela_declarada,
       -- A quota do BLOCO. NULL enquanto a fronteira for alvo — não porque o
       -- número não exista, mas porque ele não mede o que o nome promete.
       CASE WHEN fronteira = 'alvo' THEN NULL
            WHEN palavras_bruno + palavras_tutora > 0
            THEN 100.0 * palavras_bruno / (palavras_bruno + palavras_tutora)
       END AS pct,
       CASE WHEN fronteira = 'alvo' THEN 'fronteira_nao_medida'
            WHEN palavras_bruno + palavras_tutora = 0 THEN 'sem_denominador'
       END AS motivo_sem_pct,
       60 AS piso_pct,
       0  AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'quota_de_fala') AS legenda
  FROM somado;

-- A legenda nova. Mantém as palavras exatas do veredito ("FALHA DO BLOCO, NÃO
-- DO ALUNO") porque elas são contrato, e troca a afirmação sobre direção de
-- erro por uma que o dado sustenta.
UPDATE metric_axes SET
    legenda = 'Quota de fala do Bruno = palavras dele / palavras totais do bloco. Denominador = palavras do bloco (dele + da tutora), nunca o tempo. Abaixo de 60 % é FALHA DO BLOCO, NÃO DO ALUNO: o bloco foi desenhado para que ele fale, e se ele não falou é o desenho que não elicitou. DIREÇÃO DO ERRO, corrigida na Fase 5: barge-in NÃO subconta o Bruno — o corte é assimétrico e só trunca a TUTORA, que é o denominador, e truncar denominador SOBE a quota. Além disso ele nunca disparou: interrompida=1 em 0 dos 310 turnos das 9 sessões. O que de fato desloca o numerador é o text_live da Live não ser verbatim, e o sinal disso VARIA: contra o verbatim do avaliador a razão foi 1,48 na sessao 6, 1,02 na 7 e 0,94 na 8. Logo a quota NAO e piso: e uma estimativa de direcao incerta. E quota de bloco so aparece quando session_blocks.fronteira = marca; enquanto for alvo ela sai NULL com motivo fronteira_nao_medida, porque o bloco declarado pode conter conversa livre — na sessao 9 continha 534 s dela.'
 WHERE axis = 'quota_de_fala';
