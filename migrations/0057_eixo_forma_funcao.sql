-- Fase 7, bloco 8 — o eixo forma × função, sobre `error_events.severity`.
--
-- ---------------------------------------------------------------------------
-- O mapeamento, e por que ele não é implícito em código
-- ---------------------------------------------------------------------------
-- `severity` já existe (`migrations/0001_init.sql`), 3 valores:
-- `impede_compreensao`, `marca_estrangeiro`, `registro`. A distinção
-- forma×função que a pedagogia da missão precisa (Bloco 5: "erro de forma
-- não impede compreensão automaticamente") já está codificada AÍ — só
-- nunca foi lida por esse nome. O mapeamento é:
--
--   severity = 'impede_compreensao'                  -> função
--   severity IN ('marca_estrangeiro', 'registro')     -> forma
--   severity IS NULL                                  -> desconhecida
--
-- Escrito em `metric_axes.legenda`, não implícito num `if` em Python — o
-- mesmo padrão de `v_quota_fala` (piso vive na view E no módulo, com teste
-- que compara os dois). Aqui a legenda É a fonte, porque não há módulo
-- Python dono da regra (ela é derivada, não medida por cálculo).
--
-- ---------------------------------------------------------------------------
-- A ressalva que a legenda carrega, sempre
-- ---------------------------------------------------------------------------
-- `severity` vem de UMA chamada de modelo — não tem o gate de duas engines
-- que `category` tem (I-2, ver `ARCHITECTURE.md` §7.1). Um eixo que decide
-- forma×função sobre um julgamento não confirmado por segunda engine é mais
-- fraco que o eixo de categoria, e a legenda diz isso toda vez que alguém
-- lê o número — não só na primeira.
--
-- ---------------------------------------------------------------------------
-- C-9: nada sai da fila
-- ---------------------------------------------------------------------------
-- `v_forma_funcao` é aditiva — um SELECT sobre `error_events` que já
-- existem. Nenhuma linha muda de estado, nenhum card deixa de ser
-- candidato por causa dela. É eixo paralelo, como `erros_ancorados` (F6.1).

CREATE VIEW v_forma_funcao AS
SELECT session_id,
       category,
       severity,
       CASE
         WHEN severity = 'impede_compreensao' THEN 'funcao'
         WHEN severity IN ('marca_estrangeiro', 'registro') THEN 'forma'
         ELSE 'desconhecida'
       END AS eixo,
       count(*) AS n,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'forma_funcao') AS legenda
  FROM error_events
 GROUP BY session_id, category, severity;

INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES
('forma_funcao', 'v_forma_funcao',
 'error_events com severity NAO NULL, agrupados por sessao/categoria/severity', 0, 0, 1,
 'severity = impede_compreensao vira funcao; marca_estrangeiro e registro viram forma; NULL vira desconhecida. RESSALVA: severity vem de UMA chamada de modelo, sem o gate de duas engines que category tem (I-2) -- este eixo e mais fraco que o de categoria, e isso vale toda vez que o numero e citado, nao so na primeira. Eixo PARALELO (C-9): nada sai da fila de cards por causa dele.',
 'F7.8');
