-- Fase 6, decisão 2 — o piso do drill, e ele nasce SEM NÚMERO.
--
-- ---------------------------------------------------------------------------
-- O que foi demonstrado antes desta migration existir
-- ---------------------------------------------------------------------------
-- `PROPOSTAS-DE-RITMO-DO-BLOCO.md` §3 decompôs a fala do bloco de gramática da
-- sessão 10: **437 palavras da tutora contra 104 dele**, metade emissão de
-- tarefa, e **112 palavras são a mesma frase-moldura dita 16 vezes**. As três
-- mudanças de desenho propostas, aplicadas JUNTAS, dão **51,1 %**. Chegar aos
-- 60 % exigiria o Bruno falar **3,8× mais** do que falou.
--
-- Num drill a tutora enuncia o item e devolve a forma certa; isso soma mais
-- palavras do que a frase que ele produz. **60 % aplicado a um drill mede a
-- definição de drill.** O piso de 60 % continua valendo para a SESSÃO inteira e
-- para todo bloco que não seja drill — ele não foi mexido.
--
-- O piso do `grammatik` passa a ser NULL: NÃO CALIBRADO. Inventar 30 % ou 40 %
-- agora seria fabricar critério, que é exatamente o que a §E do enunciado
-- proíbe. Enquanto for NULL, a quota do bloco **sai como número e sem
-- julgamento**.
--
-- ---------------------------------------------------------------------------
-- Por que NULL e não uma coluna `tem_piso`
-- ---------------------------------------------------------------------------
-- Porque quem lê a view em laço tem de tropeçar no NULL. Uma coluna booleana ao
-- lado de um piso de 60 % deixaria o caminho ingênuo — `if pct < piso_pct` —
-- funcionando e reprovando o drill em silêncio. Com NULL a comparação não
-- acontece, e a tela precisa dizer alguma coisa. É a mesma disciplina do
-- `t_ms NULL / medido = 0` da latência.

PRAGMA foreign_keys = ON;

DROP VIEW v_quota_fala;

-- Reescrita a partir da definição VIVA (0027/0028), não da 0025: `fronteira`,
-- `pct_janela_declarada` e `motivo_sem_pct` chegaram depois, e recriar a view
-- da versão antiga apagaria os três. A única mudança é `piso_pct`.
CREATE VIEW v_quota_fala AS
WITH bloco AS (
    SELECT session_id, kind, category, t_start_ms, t_end_ms, fronteira
      FROM session_blocks
    UNION ALL
    -- O formato livre é um bloco só, e a fronteira dele é a própria sessão —
    -- que É medida (`sessions.duration_s`). Por isso `sessao`, e não `alvo`.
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
       CASE WHEN palavras_bruno + palavras_tutora > 0
            THEN 100.0 * palavras_bruno / (palavras_bruno + palavras_tutora)
       END AS pct_janela_declarada,
       CASE WHEN fronteira = 'alvo' THEN NULL
            WHEN palavras_bruno + palavras_tutora > 0
            THEN 100.0 * palavras_bruno / (palavras_bruno + palavras_tutora)
       END AS pct,
       CASE WHEN fronteira = 'alvo' THEN 'fronteira_nao_medida'
            WHEN palavras_bruno + palavras_tutora = 0 THEN 'sem_denominador'
       END AS motivo_sem_pct,
       -- Fase 6, decisão 2: NULL = não calibrado. Espelha `PISO_POR_KIND` em
       -- `tutor/session/quota.py`, e há teste que compara os dois lados —
       -- dois pisos divergindo em silêncio seria o `v_eixo_rede_modelo` outra
       -- vez, só que reprovando um bloco em vez de sumir com ele.
       CASE WHEN kind = 'grammatik' THEN NULL ELSE 60 END AS piso_pct,
       0  AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'quota_de_fala') AS legenda
  FROM somado;

UPDATE metric_axes SET
    legenda = legenda || ' | PISO DO DRILL (Fase 6, decisao 2): bloco kind=grammatik tem piso PROPRIO e ele nasce NAO CALIBRADO (NULL). 60 % aplicado a um drill mede a definicao de drill — a tutora enuncia o item e devolve a forma certa, e isso soma mais palavras do que a frase que ele produz. Medido no bloco da sessao 10: 437 palavras dela contra 104 dele, 112 delas a mesma frase-moldura 16 vezes; as tres mudancas de desenho propostas, JUNTAS, dao 51,1 %, e chegar a 60 % exigiria ele falar 3,8x mais. Enquanto o piso for NULL a quota do drill sai como NUMERO e SEM veredito — inventar 30 % ou 40 % seria fabricar criterio. O piso de 60 % continua valendo para a sessao inteira e para os outros blocos. E o melhor bloco ja medido nao foi desenhado para nada: o aquecimento da sessao 11, com 36,2 %, contra 27,2 % do drill da mesma sessao. Isso NAO esta explicado e n=2 nao e tendencia.'
 WHERE axis = 'quota_de_fala';
