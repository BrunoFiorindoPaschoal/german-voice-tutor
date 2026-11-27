-- 0068 — `offered`: o fato entrou no prompt de uma sessão. E o laço fecha.
--
-- ### O achado (2026-09-25, sessão 23)
--
-- Em 17 sessões, `bruno_fact_events` tinha SÓ eventos `extracted`: zero
-- `reaffirmed`, zero `contradicted`, zero `asked`. A promoção do F5.17 casa a
-- `fact_key` EXATA — o Bruno teria de repetir a mesma frase normalizada — e
-- `desmentir()` nunca teve chamador. Todo fato ficava `provisorio` para sempre,
-- e o prompt manda PERGUNTAR sobre provisório: a tutora reabria as mesmas
-- perguntas em toda sessão. É o laço sem saída que o F5.17 já descreveu, com
-- a porta que ele abriu estreita demais para alguém passar.
--
-- ### O que muda aqui
--
-- `offered` = o fato foi RENDERIZADO no prompt de sistema daquela sessão
-- (`runner` grava, logo depois de `para_revisitar_espalhado`). É fato de
-- código, não juízo: diz que a tutora TEVE o fato, não que perguntou. Por isso
-- não é `asked`, que continua sem escritor — gravar `asked` aqui seria a
-- legenda errada do achado 7 outra vez.
--
-- Com `offered`, o provisório oferecido em N sessões reais sem ser reafirmado
-- ADORMECE (sai do rodízio; `facts.OFERTAS_ATE_ADORMECER`). Sem backfill: não
-- se sabe o que entrou nos prompts antigos, e inventar seria pior que começar
-- do zero.
--
-- SQLite não altera CHECK: a tabela é reconstruída. Ninguém a referencia por
-- FK (ela é a filha), então `DROP` com FK ligado passa — diferente da 0056. As
-- três views que a leem saem antes e voltam iguais, só `v_memoria` ganha
-- `n_ofertas`.

DROP VIEW IF EXISTS v_memoria;
DROP VIEW IF EXISTS v_memoria_promocao;
DROP VIEW IF EXISTS v_memoria_precisao;

CREATE TABLE bruno_fact_events_novo (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fact_id     INTEGER NOT NULL REFERENCES bruno_facts(id),
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    occurred_at TEXT    NOT NULL,
    event_type  TEXT    NOT NULL CHECK (event_type IN (
                    -- extraído da fala dele, nasce provisório
                    'extracted',
                    -- a tutora perguntou sobre um provisório (SEM escritor)
                    'asked',
                    -- ele reafirmou → autoriza promoção
                    'reaffirmed',
                    -- ele negou → métrica de precisão
                    'contradicted',
                    -- 0068: o fato estava no prompt daquela sessão
                    'offered')),
    evidence_de TEXT,
    UNIQUE (fact_id, session_id, event_type)
);

INSERT INTO bruno_fact_events_novo
       (id, fact_id, session_id, occurred_at, event_type, evidence_de)
SELECT id, fact_id, session_id, occurred_at, event_type, evidence_de
  FROM bruno_fact_events;

DROP TABLE bruno_fact_events;
ALTER TABLE bruno_fact_events_novo RENAME TO bruno_fact_events;
CREATE INDEX idx_fact_events_sessao ON bruno_fact_events(session_id, event_type);

CREATE VIEW v_memoria AS
SELECT f.id, f.dominio, f.status, f.first_seen, f.first_session_id,
       f.last_confirmed, f.n_confirmacoes,
       f.fact_de,
       (SELECT count(*) FROM bruno_fact_events e WHERE e.fact_id = f.id) AS n_eventos,
       (SELECT count(*) FROM bruno_fact_events e
         WHERE e.fact_id = f.id AND e.event_type = 'offered') AS n_ofertas
  FROM bruno_facts f;

CREATE VIEW v_memoria_promocao AS
SELECT e.session_id,
       COUNT(*) FILTER (WHERE e.event_type = 'reaffirmed') AS n_promovidos,
       COUNT(*) FILTER (WHERE e.event_type = 'asked')      AS n_perguntados,
       'fatos provisórios perguntados na sessão' AS denominador,
       0                                         AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'memoria_promocao')
           AS legenda
  FROM bruno_fact_events e
 GROUP BY e.session_id;

CREATE VIEW v_memoria_precisao AS
SELECT e.session_id,
       COUNT(*) FILTER (WHERE e.event_type = 'contradicted') AS n_desmentidos,
       COUNT(*) FILTER (WHERE e.event_type IN ('asked', 'reaffirmed',
                                               'contradicted')) AS n_usados,
       'fatos usados na sessão'  AS denominador,
       0                         AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'memoria_precisao')
           AS legenda
  FROM bruno_fact_events e
 GROUP BY e.session_id;

-- A legenda da 0038 dizia «só o do meio tem escritor». Deixa de ser verdade:
-- `contradicted` ganha escritor (`facts.aplicar_reencontros`). `asked`
-- continua sem — `offered` NÃO entra no denominador, porque ter o fato no
-- prompt não é tê-lo usado.
UPDATE metric_axes
   SET legenda = 'contagens, NUNCA porcentagem: `n_usados` conta `asked`, `reaffirmed` e `contradicted`; desde a 0068 os dois últimos têm escritor (o juízo de reencontro da extração pós-sessão, com âncora I-1 e sessão posterior), `asked` continua sem. `offered` (fato no prompt) não entra: ter o fato não é usá-lo. Não-monotônica de propósito — um desmentido DERRUBA a taxa.'
 WHERE axis = 'memoria_precisao';
