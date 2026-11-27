-- Fase 4, bloco 5 — o eixo de gramática. §7.2.
--
-- ---------------------------------------------------------------------------
-- Duas premissas do enunciado, checadas no banco antes de construir em cima
-- ---------------------------------------------------------------------------
--
-- 1. "Tópicos = as 17 categorias da CHECK de `error_events`". **Confere**: são
--    17 exatamente, e estão replicadas abaixo na CHECK desta tabela. Não há
--    taxonomia nova nesta migration, e não deve haver em nenhuma outra.
--
-- 2. "Prioridade para a categoria que apareceu em `error_events` recentes."
--    Confere como intenção, **mas não como consulta**: `error_events.created_at`
--    é o instante em que a AVALIAÇÃO rodou, não o instante em que o Bruno
--    falou. Medido: as sessões 7 e 8 aconteceram com 5 h de diferença e foram
--    avaliadas com **2 min** de diferença (20:14:33 e 20:16:25). Ordenar por
--    `created_at` ordenaria pela ordem em que EU rodei o avaliador. A recência
--    aqui é sempre `sessions.started_at` via `session_id` — está no
--    `gramatica.recencia()`, com teste que falha se alguém trocar de volta.
--
-- ---------------------------------------------------------------------------
-- O número que decide o desenho: 8 de 17
-- ---------------------------------------------------------------------------
-- Medido em 2026-08-06 sobre as 4 sessões avaliadas: 26 `error_events` em
-- **8 categorias**. As outras **9 nunca apareceram** — konjunktiv, genitiv,
-- wechselpraeposition, konnektor, register, nominalstil,
-- wortstellung_information, umschreibung, lusismus.
--
-- Consequência direta sobre a "escolha híbrida": se a prioridade por recência
-- fosse a única fonte, **9 dos 17 tópicos nunca seriam escolhidos**, para
-- sempre, e o eixo pareceria funcionar. A metade rotativa não é diversidade
-- decorativa: é a única coisa que alcança o tópico sem erro observado. E
-- "sem erro observado" não é "dominado" — pode ser que o Bruno evite a
-- estrutura, que é precisamente o que `umschreibung` mede.
--
-- Por isso as 17 linhas nascem aqui, todas, com tudo NULL. Tópico nunca
-- ensinado é uma LINHA que existe e ordena primeiro, não uma ausência.

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------------ grammar_topics
-- Estado por tópico. **Não é FSRS e não pretende ser** (§12: não existe um
-- segundo scheduler). Não há stability, não há difficulty, não há meia-vida:
-- há o último desfecho e um intervalo fixo por desfecho, no espírito do 30/7
-- que o F2.17 já calibrou para a coorte.
CREATE TABLE grammar_topics (
    category TEXT PRIMARY KEY CHECK (category IN (
        'adjektivdeklination', 'genus', 'kasus_rektion', 'wechselpraeposition',
        'praepositionalverb', 'verbstellung', 'konjunktiv', 'genitiv',
        'kollokation', 'modalpartikel', 'konnektor', 'register',
        'nominalstil', 'wortstellung_information',
        'lexikalische_luecke', 'umschreibung', 'lusismus'
    )),
    -- NULL = nunca ensinado. Ordena primeiro em ASC, igual ao C-F4-8.
    last_taught_at      TEXT,
    last_taught_session INTEGER REFERENCES sessions(id),
    -- 'pendente' é ensinado-e-ainda-sem-veredito, e é um estado de verdade:
    -- o veredito vem da sessão SEGUINTE (ver `grammar_blocks` abaixo), então
    -- existe uma janela real em que o tópico não é nem superado nem reincidido.
    last_outcome TEXT CHECK (last_outcome IS NULL OR
                             last_outcome IN ('superado', 'reincidiu', 'pendente')),
    n_taught INTEGER NOT NULL DEFAULT 0 CHECK (n_taught >= 0)
);

INSERT INTO grammar_topics (category) VALUES
    ('adjektivdeklination'), ('genus'), ('kasus_rektion'), ('wechselpraeposition'),
    ('praepositionalverb'), ('verbstellung'), ('konjunktiv'), ('genitiv'),
    ('kollokation'), ('modalpartikel'), ('konnektor'), ('register'),
    ('nominalstil'), ('wortstellung_information'),
    ('lexikalische_luecke'), ('umschreibung'), ('lusismus');

-- ------------------------------------------------------------ grammar_blocks
-- Um bloco de gramática dado numa sessão. C-F4-12: o bloco é uma TAREFA com
-- saída obrigatória, nunca explicação — isso é desenho de prompt e vive no
-- `prompt.py`; o que a tabela guarda é o resultado.
CREATE TABLE grammar_blocks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    category    TEXT    NOT NULL REFERENCES grammar_topics(category),
    -- Qual metade da escolha híbrida trouxe este tópico. Sem isto não dá para
    -- responder "a metade rotativa está pagando por si?", que é a pergunta que
    -- decide se o desenho fica.
    escolha     TEXT    NOT NULL CHECK (escolha IN ('reativo', 'rotativo')),

    -- === autoavaliação × veredito ==========================================
    -- O Bruno diz em alemão, no fim do bloco, como acha que foi. Isso NÃO
    -- alimenta o intervalo — se alimentasse, o eixo mediria a confiança dele e
    -- não a língua. O intervalo vem de `verdict`, e só dele.
    self_assessment TEXT CHECK (self_assessment IS NULL OR
                                self_assessment IN ('sicher', 'unsicher')),
    self_at         TEXT,

    -- Veredito do lote, da sessão SEGUINTE. Ver a nota de desenho no módulo:
    -- reincidência na MESMA sessão mediria eco imediato, que é o erro que a
    -- partição A × B já custou caro para não cometer.
    verdict     TEXT    CHECK (verdict IS NULL OR verdict IN ('superado', 'reincidiu')),
    verdict_at  TEXT,
    -- Quantos `error_events` da categoria apareceram na sessão que julgou.
    -- Guardado porque `superado` é a ausência de algo, e ausência sem o
    -- denominador ao lado não é auditável depois.
    verdict_session INTEGER REFERENCES sessions(id),
    n_erros_depois  INTEGER CHECK (n_erros_depois IS NULL OR n_erros_depois >= 0),

    created_at  TEXT    NOT NULL,
    UNIQUE (session_id, category),
    -- Veredito sem a sessão que o produziu é afirmação sem prova, a mesma
    -- disciplina de `evidence_de` em `error_events`.
    CHECK (verdict IS NULL OR (verdict_session IS NOT NULL AND verdict_at IS NOT NULL))
);
CREATE INDEX idx_gblocks_sess ON grammar_blocks(session_id);
CREATE INDEX idx_gblocks_cat  ON grammar_blocks(category, created_at);

-- O veredito não pode preceder a avaliação da sessão que o julga. Sem isto,
-- um `julgar()` chamado cedo demais leria uma sessão com zero `error_events`
-- porque o avaliador ainda não rodou, e gravaria **'superado' para todo mundo**
-- — a falha silenciosa perfeita: número bom, causa nenhuma.
CREATE TRIGGER trg_veredito_exige_sessao_avaliada
BEFORE UPDATE OF verdict ON grammar_blocks
WHEN NEW.verdict IS NOT NULL
 AND (SELECT status FROM sessions WHERE id = NEW.verdict_session) <> 'evaluated'
BEGIN
    SELECT RAISE(ABORT, 'veredito de bloco de gramatica exige sessao julgadora com status evaluated — zero error_events numa sessao nao avaliada significa avaliador nao rodou, nao aluno acertou');
END;

-- ---------------------------------------------------------------- views (C-F4-2)
-- Todo eixo declara denominador e monotonicidade NA PRÓPRIA VIEW, em coluna,
-- para que a UI do bloco 9 não possa renderizar o número sem eles.

CREATE VIEW v_gramatica_cobertura AS
SELECT
    (SELECT count(*) FROM grammar_topics WHERE n_taught > 0)  AS numerador,
    17                                                        AS denominador,
    1                                                         AS monotonico,
    'Tópicos já trabalhados ao menos uma vez, de 17. Sobe e nunca desce — não diz nada sobre domínio, só sobre cobertura. 9 dos 17 nunca apareceram em error_events: cobertura baixa aqui pode ser o eixo funcionando (rotação ainda não chegou lá), nunca o aluno.' AS legenda;

CREATE VIEW v_gramatica_calibracao AS
SELECT
    sum(CASE WHEN self_assessment = 'sicher'   AND verdict = 'reincidiu' THEN 1 ELSE 0 END) AS superconfianca,
    sum(CASE WHEN self_assessment = 'unsicher' AND verdict = 'superado'  THEN 1 ELSE 0 END) AS subestima,
    sum(CASE WHEN (self_assessment = 'sicher'   AND verdict = 'superado')
                OR (self_assessment = 'unsicher' AND verdict = 'reincidiu') THEN 1 ELSE 0 END) AS calibrado,
    count(*) AS denominador,
    0        AS monotonico,
    'Delta entre a autoavaliação em alemão e o veredito do lote. Denominador = blocos com AMBOS preenchidos, que é sempre menor que o total de blocos: o veredito só chega na sessão seguinte. Não é monotônico e não é nota — superconfiança alta é informação sobre onde a correção precisa ser explícita.' AS legenda
  FROM grammar_blocks
 WHERE self_assessment IS NOT NULL AND verdict IS NOT NULL;
