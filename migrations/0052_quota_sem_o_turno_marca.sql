-- 0052 — a quota de bloco não conta a própria marca como fala do bloco.
--
-- ---------------------------------------------------------------------------
-- O que foi medido antes desta migration existir
-- ---------------------------------------------------------------------------
-- `fronteira.aplicar()` fecha o bloco que a marca encerra em
-- `t_end_ms = marca.t_ms` — o `ended_ms` do próprio turno em que a tutora diz
-- "Soweit der Grammatikblock." ou "So, jetzt zum Grammatikblock." — e abre o
-- seguinte em `t_start_ms = marca.t_ms + 1`. Por construção, o turno da marca
-- tem `started_ms <= t_end_ms` e nunca `started_ms >= t_end_ms + 1`: ele cai
-- SEMPRE no bloco que fecha, nunca no que abre.
--
-- Isso por si não é bug — é natural que o anúncio conte como fala da tutora
-- dentro do bloco que ele fecha. O que `scripts/quota_por_fronteira.py` mediu
-- (2026-08-16, 15 blocos com fronteira='marca', sessões 10-18) é o TAMANHO do
-- efeito: o turno-marca sozinho, sendo transição e não conteúdo do bloco,
-- infla `palavras_tutora` e deprime `pct` — delta mediano **4,83 pp**, máximo
-- **15,22 pp** (aquecimento da sessão 16). Um bloco perto do piso pode virar
-- reprovado ou aprovado só por causa da frase-moldura que anuncia a própria
-- transição.
--
-- ---------------------------------------------------------------------------
-- A correção
-- ---------------------------------------------------------------------------
-- O turno-marca é excluído da contagem de palavras do bloco que ele fecha —
-- de AMBOS os lados, embora só apareça no de `tutor` na prática, já que quem
-- anuncia a marca é sempre a tutora. Ele não é reatribuído ao bloco seguinte:
-- é transição, não pertence a nenhum dos dois. `session_blocks.marca_turn_idx`
-- já guarda exatamente esse turno por bloco (gravado por `fronteira.aplicar`
-- desde a Fase 5), então a view não precisa de coluna nova, só de mais uma
-- condição no join.
--
-- `marca_turn_idx` pode ser NULL (bloco `alvo`, nunca teve marca) — nesse caso
-- a condição não pode ser `t.idx != NULL` (SQL trataria como falso sempre e
-- excluiria a sessão inteira do bloco); é
-- `(b.marca_turn_idx IS NULL OR t.idx != b.marca_turn_idx)`.
--
-- Se o turno de ABERTURA do bloco seguinte também cair fora da janela dele
-- (student ficou em silêncio logo após a marca, por exemplo) isso não é
-- tratado aqui: ausência de turno é ausência de denominador, que já tem
-- leitura própria (`motivo_sem_pct = 'sem_denominador'`) e não é este bug.

PRAGMA foreign_keys = ON;

DROP VIEW v_quota_fala;

CREATE VIEW v_quota_fala AS
WITH bloco AS (
    SELECT session_id, kind, category, t_start_ms, t_end_ms, fronteira,
           marca_turn_idx
      FROM session_blocks
    UNION ALL
    SELECT s.id, 'livre', NULL, 0, NULL, 'sessao', NULL FROM sessions s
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
                     AND (b.t_end_ms IS NULL OR t.started_ms <= b.t_end_ms)
                     -- 0052: o turno que ANUNCIA a fronteira não é conteúdo
                     -- do bloco que ele fecha.
                     AND (b.marca_turn_idx IS NULL OR t.idx != b.marca_turn_idx)))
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
       CASE WHEN kind = 'grammatik' THEN NULL ELSE 60 END AS piso_pct,
       0  AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'quota_de_fala') AS legenda
  FROM somado;

UPDATE metric_axes SET
    legenda = legenda || ' | 0052: o turno que ANUNCIA a fronteira (a frase-moldura "Soweit der Grammatikblock."/"So, jetzt zum Grammatikblock.") deixou de contar como palavra do bloco que ele fecha. Medido em scripts/quota_por_fronteira.py contra as sessoes 10-18: delta mediano 4,83 pp, maximo 15,22 pp (aquecimento da sessao 16) — perto do piso isso decide aprovado/reprovado sozinho. O turno excluido nao vai para o bloco seguinte: e transicao, nao conteudo de nenhum dos dois lados.'
 WHERE axis = 'quota_de_fala';
