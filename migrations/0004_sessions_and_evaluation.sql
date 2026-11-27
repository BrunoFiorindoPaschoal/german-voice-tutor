-- Fase 1 — loop de voz. Bloco F1.0.
--
-- Regra desta migration: CRIAR SÓ O QUE FALTA. `sessions`, `fluency_metrics`,
-- `error_log`, `lexical_gaps` e `production_events` já existem das migrations
-- 0001/0003 e estão todas vazias — nenhuma é recriada, nenhuma CHECK existente
-- é alterada. `production_events` em particular é intocada: a CHECK que exige
-- `mode` + `evidence_de` para `produced` é contrato (I-1) e fica como está.
--
-- O que esta migration acrescenta, em uma frase: o registro de uma SESSÃO
-- (turnos, pauta, áudio) e o registro da AVALIAÇÃO dela (dois transcripts, as
-- divergências entre eles, o JSON do avaliador, os erros detectados).
--
-- Os invariantes I-1/I-2/I-3 do ARCHITECTURE.md §7.1 aparecem aqui como CHECK,
-- não como convenção. Um invariante que só vive no código Python é um
-- invariante que a próxima refatoração revoga sem perceber.

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------- sessions (ALTER)
-- Toda sessão tem agenda E critério de saída — é tese arquitetural, não
-- opcional. `agenda` já existe em 0001; o critério de saída faltava.
ALTER TABLE sessions ADD COLUMN exit_criterion TEXT;
ALTER TABLE sessions ADD COLUMN exit_met INTEGER
    CHECK (exit_met IS NULL OR exit_met IN (0, 1));
ALTER TABLE sessions ADD COLUMN status TEXT NOT NULL DEFAULT 'planned'
    CHECK (status IN ('planned', 'running', 'completed', 'aborted', 'evaluated'));
-- Qual backend conversou (ADR 0001). Gravado por sessão porque a decisão é
-- reversível por config: sem isto, uma troca de backend torna as sessões
-- antigas incomparáveis com as novas e ninguém sabe por quê.
ALTER TABLE sessions ADD COLUMN backend TEXT;
ALTER TABLE sessions ADD COLUMN backend_model TEXT;
-- D-1: falha ao gravar é falha da sessão. Esta coluna é o registro do porquê
-- de um `status='aborted'`, para que "a sessão não gravou" nunca vire silêncio.
ALTER TABLE sessions ADD COLUMN abort_reason TEXT;

-- --------------------------------------------------------- session_turns
-- O texto aqui vem do transcript da Live API e é ÍNDICE, nunca insumo de
-- veredito (D-2). O nome da coluna diz isso de propósito: quem escrever
-- `text_live` num prompt de avaliação vai ter que digitar o `_live`.
CREATE TABLE session_turns (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    idx         INTEGER NOT NULL,
    speaker     TEXT    NOT NULL CHECK (speaker IN ('user', 'tutor')),
    text_live   TEXT    NOT NULL,
    -- Offsets em ms desde o início da sessão. Vêm do VAD LOCAL para o usuário
    -- (D-4); a Live API não emite frames de turno.
    started_ms  INTEGER,
    ended_ms    INTEGER,
    -- `LiveServerMessage` cru quando houver: é o único lugar com o que o
    -- servidor de fato mandou.
    raw         TEXT,
    created_at  TEXT    NOT NULL,
    UNIQUE (session_id, idx)
);
CREATE INDEX idx_turns_session ON session_turns(session_id, idx);

-- ------------------------------------------------------- session_targets
-- A pauta da sessão, item a item, congelada no momento do plano. `lemma_t0`
-- é copiado aqui pelo mesmo motivo que em `cohort_members`: o espelho é
-- descartável e a pauta tem que sobreviver a um rebuild dele.
CREATE TABLE session_targets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    note_id     INTEGER NOT NULL,
    position    INTEGER NOT NULL,
    source_list TEXT    NOT NULL
        CHECK (source_list IN ('cohort', 'due', 'leech', 'dead_vocab')),
    lemma_at_plan TEXT  NOT NULL,
    artikel_at_plan TEXT,
    gloss_pt    TEXT,
    stability_at_plan REAL,
    -- Item com `elicitable=false` (quarentena de lema) NUNCA entra como alvo de
    -- produção isolada. A coluna existe para que isso seja auditável depois, e
    -- o default é o caso seguro.
    elicitable  INTEGER NOT NULL DEFAULT 1 CHECK (elicitable IN (0, 1)),
    elicited    INTEGER NOT NULL DEFAULT 0 CHECK (elicited IN (0, 1)),
    produced    INTEGER NOT NULL DEFAULT 0 CHECK (produced IN (0, 1)),
    created_at  TEXT    NOT NULL,
    UNIQUE (session_id, note_id)
);
CREATE INDEX idx_targets_session ON session_targets(session_id, position);

-- -------------------------------------------------------- asr_transcripts
-- Um por engine por sessão. DUAS engines é requisito arquitetural (I-2/I-3),
-- não otimização: com uma só, I-2 e a flag de pronúncia são inimplementáveis.
CREATE TABLE asr_transcripts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   INTEGER NOT NULL REFERENCES sessions(id),
    engine       TEXT    NOT NULL
        CHECK (engine IN ('groq', 'gemini', 'faster_whisper')),
    -- Rótulo da condição do baseline §10 (C1/C2/C3/C4). Sem ele não dá para
    -- comparar uma rodada de sessão contra
    -- `baselines/asr_error_preservation/2026-08-04.json`.
    config_label TEXT    NOT NULL,
    -- Id EXATO do modelo, nunca alias. `-latest` produziu o 75% irreprodutível
    -- do C4 e está proibido em rodada de baseline.
    model        TEXT    NOT NULL,
    -- I-1: transcrição verbatim, com todo erro preservado. Não-vazia por CHECK.
    text         TEXT    NOT NULL CHECK (text <> ''),
    audio_path   TEXT    NOT NULL,
    raw          TEXT,
    created_at   TEXT    NOT NULL,
    UNIQUE (session_id, config_label)
);
CREATE INDEX idx_asr_session ON asr_transcripts(session_id);

-- ------------------------------------------------------- asr_divergences
-- I-3: divergência é SINAL, nunca erro a suprimir. Guarda os dois lados com o
-- trecho isolado — não escolhe vencedor, não sobrescreve, não guarda só o mais
-- confiante. É insumo de duas coisas que se perdem se ela sumir: a própria
-- regra I-2 (é a AUSÊNCIA de concordância que rebaixa a confiança) e a flag de
-- pronúncia (R inicial realizado como H).
CREATE TABLE asr_divergences (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    transcript_a_id INTEGER NOT NULL REFERENCES asr_transcripts(id),
    transcript_b_id INTEGER NOT NULL REFERENCES asr_transcripts(id),
    -- O trecho divergente de CADA lado, isolado. String vazia é divergência
    -- por omissão (uma engine ouviu, a outra não) e é legítima — por isso não
    -- há CHECK de não-vazio aqui, ao contrário de `asr_transcripts.text`.
    span_a        TEXT    NOT NULL,
    span_b        TEXT    NOT NULL,
    -- Posição em palavras dentro do transcript A; offset temporal quando
    -- houver word timestamps (a Live API não dá — ver R3 do spike).
    token_index   INTEGER,
    offset_s      REAL,
    kind          TEXT    NOT NULL DEFAULT 'substitution'
        CHECK (kind IN ('substitution', 'insertion', 'deletion')),
    created_at    TEXT    NOT NULL,
    CHECK (transcript_a_id <> transcript_b_id)
);
CREATE INDEX idx_diverg_session ON asr_divergences(session_id);

-- ------------------------------------------------------------ evaluations
-- O JSON cru do avaliador, válido ou não. Inválido também se grava: é o que
-- permite auditar o retry do §9 em vez de descobrir a taxa de falha por
-- impressão.
CREATE TABLE evaluations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    model       TEXT    NOT NULL,
    raw_json    TEXT    NOT NULL,
    valid       INTEGER NOT NULL CHECK (valid IN (0, 1)),
    retries     INTEGER NOT NULL DEFAULT 0,
    validation_error TEXT,
    -- I-1 no nível do banco: um veredito válido é impossível sem transcrição
    -- verbatim no mesmo turno. `transcript_id` aponta para o transcript que
    -- ancorou o juízo. Sem ele, `valid` não pode ser 1.
    transcript_id INTEGER REFERENCES asr_transcripts(id),
    created_at  TEXT    NOT NULL,
    CHECK (valid = 0 OR transcript_id IS NOT NULL)
);
CREATE INDEX idx_eval_session ON evaluations(session_id);

-- ----------------------------------------------------------- error_events
-- Taxonomia FECHADA do SPEC §7 — B2→C1, sem categorias A1/A2. A CHECK é o
-- enum: categoria fora da lista não entra, e é erro de escrita, não silêncio.
--
-- Substitui `error_log` (0001), que estava vazia, tinha `source` restrito a
-- languagetool/llm/both e não tinha onde guardar `engines_agree` — sem o qual
-- I-2 não é expressável. A `0005` dropa aquela tabela; ver a justificativa lá.
CREATE TABLE error_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    evaluation_id INTEGER REFERENCES evaluations(id),
    category    TEXT    NOT NULL CHECK (category IN (
        -- precisão residual
        'adjektivdeklination', 'genus', 'kasus_rektion', 'wechselpraeposition',
        'praepositionalverb', 'verbstellung', 'konjunktiv', 'genitiv',
        -- naturalidade
        'kollokation', 'modalpartikel', 'konnektor', 'register',
        'nominalstil', 'wortstellung_information',
        -- fluência
        'lexikalische_luecke', 'umschreibung', 'lusismus'
    )),
    -- Trecho literal do transcript verbatim. Mesma disciplina de I-1 e da CHECK
    -- de `production_events`: afirmar um erro sem o trecho é afirmação sem prova.
    evidence_de TEXT    NOT NULL CHECK (evidence_de <> ''),
    correction_de TEXT,
    severity    TEXT    CHECK (severity IS NULL OR severity IN
        ('impede_compreensao', 'marca_estrangeiro', 'registro')),
    confidence  REAL    CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    confidence_tier TEXT NOT NULL CHECK (confidence_tier IN ('alta', 'baixa')),
    -- I-3 alimentando I-2: as duas engines concordaram no trecho?
    engines_agree INTEGER NOT NULL CHECK (engines_agree IN (0, 1)),
    -- Foi DITO ao usuário como correção categórica? I-2 diz quando pode.
    corrected_to_user INTEGER NOT NULL DEFAULT 0
        CHECK (corrected_to_user IN (0, 1)),
    related_note_id INTEGER,
    created_at  TEXT    NOT NULL,

    -- === I-2 COMO CONSTRAINT, não como convenção ===========================
    -- Morfologia sem concordância entre duas engines NÃO vira correção
    -- categórica e NÃO entra como confiança alta. Medido: nenhuma engine única
    -- passa de 70% em morfologia; o teto real é 50%, que é cara ou coroa.
    CHECK (
        category NOT IN ('adjektivdeklination', 'genus', 'kasus_rektion',
                         'wechselpraeposition', 'genitiv')
        OR engines_agree = 1
        OR (confidence_tier = 'baixa' AND corrected_to_user = 0)
    ),
    -- Corolário geral: nada é dito na cara do usuário com confiança baixa.
    CHECK (corrected_to_user = 0 OR confidence_tier = 'alta')
);
CREATE INDEX idx_errev_cat     ON error_events(category, created_at);
CREATE INDEX idx_errev_session ON error_events(session_id);

-- ------------------------------------------------- fluency_metrics (ALTER)
-- A tabela já existe com as seis colunas do §7. Falta a proveniência: sem ela,
-- não há como distinguir uma métrica computada do Silero VAD local (D-4, a
-- única válida) de uma que veio de outro lugar.
ALTER TABLE fluency_metrics ADD COLUMN computed_from TEXT
    CHECK (computed_from IS NULL OR computed_from IN ('silero_local', 'live_api'));
-- Os limiares usados no cálculo, em JSON. `long_pause_ms` NÃO ESTÁ CALIBRADO:
-- gravar o valor vigente é o que torna possível recalibrar depois sem
-- invalidar as sessões antigas — sem isto, mudar o limiar corrompe a série.
ALTER TABLE fluency_metrics ADD COLUMN vad_config TEXT;
ALTER TABLE fluency_metrics ADD COLUMN computed_at TEXT;
