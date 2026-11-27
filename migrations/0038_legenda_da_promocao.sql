-- F5.21 — a legenda de `memoria_promocao` prometia um denominador que não existe.
--
-- A varredura de fios soltos (`scripts/fios_soltos.py`) achou que
-- `ui/read.memoria_precisao()` e `ui/read.memoria_promocao()` **não têm
-- chamador**: os dois eixos têm view, têm legenda, têm função de leitura, e
-- nenhuma seção do dashboard os desenha. É o sétimo fio solto da mesma família,
-- e o primeiro achado por varredura em vez de por acidente.
--
-- Ligar a seção expôs o defeito seguinte, que é pior. O denominador de
-- `v_memoria_promocao` é `n_perguntados`, contado dos eventos `asked`, e o
-- único escritor de `asked` seria `facts.registrar_pergunta()` — que continua
-- **sem chamador de propósito** (ligá-lo exige casar paráfrase, C-9, F5.17).
--
-- Ou seja: o numerador PODE crescer (a promoção foi ligada no F5.17) e o
-- denominador é **estruturalmente zero**. Depois da sessão 11, se a promoção
-- disparar, a view devolve `1 promovido / 0 perguntados`. Uma tela que
-- dividisse isso mostraria infinito ou uma exceção; uma que arredondasse
-- mostraria um número inventado.
--
-- A legenda antiga descrevia um denominador que ninguém escreve, o que é a
-- «legenda errada» do achado 7 mais uma vez. Ela passa a dizer isso, e a seção
-- do dashboard mostra **contagens, nunca porcentagem**.
--
-- Não é o 13º do placar. É a legenda de um eixo, corrigida antes de o eixo ter
-- número — que é a única hora em que dá para corrigir sem que alguém já tenha
-- decidido alguma coisa com ela.

UPDATE metric_axes
   SET legenda = 'contagens, NUNCA porcentagem: o denominador (`n_perguntados`, eventos `asked`) é estruturalmente zero, porque `facts.registrar_pergunta()` continua sem chamador de propósito — ligá-lo exige casar paráfrase (C-9, F5.17). O numerador cresce e o denominador não: um quociente aqui seria número inventado.'
 WHERE axis = 'memoria_promocao';

UPDATE metric_axes
   SET legenda = 'contagens, NUNCA porcentagem, e pelo mesmo motivo do `memoria_promocao`: `n_usados` conta `asked`, `reaffirmed` e `contradicted`, e só o do meio tem escritor. Não-monotônica de propósito — um desmentido DERRUBA a taxa, quando houver taxa.'
 WHERE axis = 'memoria_precisao';

-- As views carregavam a legenda como STRING LITERAL, e o `metric_axes` das duas
-- estava NULL. Duas definições da mesma legenda, e a canônica vazia — o mesmo
-- defeito que o `n_palavras` registrado em runtime existe para não ter. Elas
-- passam a ler de `metric_axes`, como as views do 0031 em diante.
--
-- Consequência que vale dizer: com a legenda em NULL, desenhar estes dois eixos
-- levantaria `LegendaAusente` (C-F4-3). O dashboard começa cego, e é bem
-- possível que seja por isso que ninguém os tenha ligado.

DROP VIEW IF EXISTS v_memoria_promocao;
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

DROP VIEW IF EXISTS v_memoria_precisao;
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
