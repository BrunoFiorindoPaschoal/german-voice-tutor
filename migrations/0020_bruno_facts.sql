-- Fase 4, bloco 4 — memória sobre o Bruno. §7.2.
--
-- **NÃO é RAG.** SQLite relacional, tese (b): a inteligência mora em estado
-- estruturado fora do modelo, injetado no prompt e atualizado depois. RAG sobre
-- transcrições como memória primária está proibido na §5 do handoff e na §12
-- do spec. Não há embedding, não há busca vetorial, e a seleção do que entra no
-- prompt é uma consulta SQL com ORDER BY — auditável linha a linha.
--
-- ---------------------------------------------------------------------------
-- O risco que o Bruno mandou checar de propósito, e que é REAL
-- ---------------------------------------------------------------------------
-- "Fato extraído de transcrição contaminada vira crença permanente."
--
-- Checado, e o achado é concreto: `divergence.ancorado()` prova que o trecho
-- citado está no verbatim que o modelo emitiu. Ele **não** prova que o Bruno
-- disse aquilo. O `error_event` 51 da sessão 7 é tier `alta`, ancorado, e saiu
-- de um segmento a **9,99 pal/s** — mais de três vezes o teto da fala real
-- dele (0,2 a 2,5). Um extrator que tratasse a âncora como prova de fala
-- herdaria isso inteiro, e a crença ficaria no banco para sempre, dita de volta
-- pela tutora com toda a autoridade de um fato.
--
-- Daí as três colunas de proveniência serem NOT NULL para fato novo, e daí
-- `pal_s_na_extracao` existir: um fato de 2026 não é revisável de memória, mas
-- é revisável por consulta se o número que o autorizou estiver gravado ao lado.
--
-- C-F4-7 é condição NECESSÁRIA, não suficiente: o gate tem recall amplo de
-- 44 %, então mais da metade do segmento contaminado passa. O que segura o
-- resto é C-F4-6 — nada nasce confirmado, e a promoção exige uma segunda
-- sessão.

PRAGMA foreign_keys = ON;

-- --------------------------------------------------------------- domínios
-- Os oito da §7.2, com o rótulo do Bruno ao lado. Os valores são alemães
-- porque este rótulo é RENDERIZADO dentro do prompt de sistema, que é alemão
-- inteiro; guardá-lo em português obrigaria a uma tabela de tradução no
-- caminho de escrita do prompt, que é exatamente onde não se quer lógica.
--
--   familie  = família     arbeit  = trabalho   studium = estudo
--   alltag   = rotina      freizeit = lazer     lektuere = leitura
--   spiele   = jogos       serien  = séries
--
-- Lista FECHADA, como a taxonomia de erro do §7. Domínio novo é migration, e
-- é assim de propósito: "outros" é onde uma taxonomia vai morrer.
CREATE TABLE bruno_facts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    dominio       TEXT    NOT NULL CHECK (dominio IN (
                      'familie', 'arbeit', 'studium', 'alltag',
                      'freizeit', 'lektuere', 'spiele', 'serien')),

    -- O fato em ALEMÃO, porque é assim que ele volta para o prompt. Uma frase
    -- curta e afirmável, não um parágrafo de transcrição.
    fact_de       TEXT    NOT NULL CHECK (trim(fact_de) <> ''),
    -- Chave de deduplicação, calculada em Python (`memoria.chave`, `casefold`).
    -- Mesma razão da 0019: `lower()` do SQLite é ASCII-only e não serve para
    -- alemão.
    fact_key      TEXT    NOT NULL,

    -- ------------------------------------------------------- C-F4-6
    -- `provisorio` é o DEFAULT e é o único estado em que um fato pode nascer,
    -- garantido pelo gatilho abaixo. `desmentido` é o Bruno negando um fato
    -- que a tutora afirmou — não é apagado, porque a taxa de desmentido É a
    -- métrica de precisão da memória.
    status        TEXT    NOT NULL DEFAULT 'provisorio'
                      CHECK (status IN ('provisorio', 'confirmado', 'desmentido')),

    first_seen    TEXT    NOT NULL,
    first_session_id INTEGER NOT NULL REFERENCES sessions(id),

    -- NULL enquanto provisório, e isso é o que faz o C-F4-8 funcionar sem
    -- caso especial: `ORDER BY last_confirmed ASC` põe NULL primeiro no
    -- SQLite, ou seja, o que nunca foi confirmado é o que a tutora pergunta
    -- primeiro. É o comportamento que se quer, não um acidente — está testado.
    last_confirmed TEXT,
    last_confirmed_session_id INTEGER REFERENCES sessions(id),

    -- ---------------------------------------------- proveniência (C-F4-7)
    -- De qual transcrito o fato saiu, com o trecho literal e a taxa que
    -- autorizou a extração. `evidence_segment_id` aponta para
    -- `asr_transcripts.id` — o transcript que ANCOROU o juízo, mesma disciplina
    -- do I-1 e do join que `gate.taxas_por_error_event` já usa.
    evidence_segment_id INTEGER REFERENCES asr_transcripts(id),
    evidence_de   TEXT    NOT NULL CHECK (trim(evidence_de) <> ''),
    -- A taxa medida no momento da extração. NULL só é aceitável quando o áudio
    -- do segmento não existia — e aí o fato NÃO deveria ter sido extraído; a
    -- coluna guarda o caso para ele ser encontrável, não para ser tolerado.
    pal_s_na_extracao REAL,

    -- Quantas vezes o Bruno reafirmou. Contador de leitura; a série que vale é
    -- `bruno_fact_events`.
    n_confirmacoes INTEGER NOT NULL DEFAULT 0,

    created_at    TEXT    NOT NULL,
    UNIQUE (dominio, fact_key)
);
CREATE INDEX idx_facts_revisita ON bruno_facts(status, last_confirmed);

-- --------------------------------------------------------- a série de eventos
-- Mesmo desenho de `production_events`: o contador é derivado, a verdade é a
-- série. Sem isto, "taxa de promoção por sessão" seria irreconstruível depois
-- de o status mudar duas vezes.
CREATE TABLE bruno_fact_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fact_id     INTEGER NOT NULL REFERENCES bruno_facts(id),
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    occurred_at TEXT    NOT NULL,
    event_type  TEXT    NOT NULL CHECK (event_type IN (
                    -- extraído da fala dele, nasce provisório
                    'extracted',
                    -- a tutora perguntou sobre um provisório
                    'asked',
                    -- ele reafirmou → autoriza promoção
                    'reaffirmed',
                    -- ele negou o que a tutora afirmou → métrica de precisão
                    'contradicted')),
    evidence_de TEXT,
    UNIQUE (fact_id, session_id, event_type)
);
CREATE INDEX idx_fact_events_sessao ON bruno_fact_events(session_id, event_type);

-- ------------------------------------------------------- C-F4-6, no banco
-- Fato nasce `provisorio`. Sem exceção, sem parâmetro.
CREATE TRIGGER trg_fato_nasce_provisorio
BEFORE INSERT ON bruno_facts
WHEN NEW.status <> 'provisorio'
BEGIN
    SELECT RAISE(ABORT, 'C-F4-6: fato novo nasce provisorio — promocao exige uma sessao POSTERIOR, nunca o juiz da mesma sessao');
END;

-- E a promoção exige uma sessão DIFERENTE daquela em que o fato apareceu.
--
-- Este é o invariante inteiro em uma condição: o juiz da mesma sessão leu o
-- mesmo áudio uma vez. Deixá-lo confirmar o que ele mesmo acabou de extrair é
-- pedir que uma alucinação se confirme sozinha — e a alucinação teria a mesma
-- proveniência, o mesmo `pal/s`, a mesma âncora. Duas sessões é o que
-- introduz uma segunda escuta e o próprio Bruno como testemunha.
CREATE TRIGGER trg_promocao_so_em_sessao_posterior
BEFORE UPDATE OF status ON bruno_facts
WHEN NEW.status = 'confirmado'
 AND (NEW.last_confirmed_session_id IS NULL
      OR NEW.last_confirmed_session_id = OLD.first_session_id)
BEGIN
    SELECT RAISE(ABORT, 'C-F4-6: promocao a confirmado exige sessao POSTERIOR a first_session_id');
END;

-- ------------------------------------------------------------ as duas views
-- C-F4-1 já valendo (a UI lê view, nunca tabela) e C-F4-2 (todo eixo declara
-- denominador e monotonicidade). As duas colunas de declaração são literais na
-- view de propósito: elas viajam JUNTO com o número, e não na cabeça de quem
-- plota.

-- Precisão da memória: fato afirmado pela tutora que o Bruno DESMENTE.
-- Denominador = fatos que a tutora teve autorização de afirmar naquela sessão,
-- ou seja, os confirmados. NÃO é monotônica: um desmentido derruba a taxa, e
-- é isso mesmo que se quer que ela faça.
CREATE VIEW v_memoria_precisao AS
SELECT e.session_id,
       COUNT(*) FILTER (WHERE e.event_type = 'contradicted') AS n_desmentidos,
       COUNT(*) FILTER (WHERE e.event_type IN ('asked', 'reaffirmed',
                                               'contradicted'))  AS n_usados,
       'fatos usados na sessão'  AS denominador,
       0                         AS monotonico,
       'não-monotônica de propósito: um desmentido DERRUBA a taxa. n pequeno — leia o denominador antes do percentual.' AS legenda
  FROM bruno_fact_events e
 GROUP BY e.session_id;

-- Taxa de promoção provisorio → confirmado, por sessão.
CREATE VIEW v_memoria_promocao AS
SELECT e.session_id,
       COUNT(*) FILTER (WHERE e.event_type = 'reaffirmed') AS n_promovidos,
       COUNT(*) FILTER (WHERE e.event_type = 'asked')      AS n_perguntados,
       'fatos provisórios perguntados na sessão' AS denominador,
       0                                         AS monotonico,
       'o denominador é o que a tutora PERGUNTOU, não a base inteira: um fato nunca perguntado não conta como promoção falhada.' AS legenda
  FROM bruno_fact_events e
 GROUP BY e.session_id;
