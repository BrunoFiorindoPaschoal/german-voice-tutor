-- 0069 — memória por sessão (2026-10-16). Substitui `bruno_facts` como memória
-- que chega ao prompt: um resumo por sessão em três granularidades e um
-- dossiê vivo, reescrito a cada sessão. As tabelas `bruno_facts*` ficam no
-- schema sem uso (migrations são append-only).
--
-- Fonte: `session_turns.text_live` (os dois lados), não `asr_transcripts` — a
-- memória precisa existir no fim da sessão, sem `tutor eval run`, e no sandbox.

CREATE TABLE session_summaries (
    session_id   INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    detalhado_de TEXT NOT NULL,
    kurz_de      TEXT NOT NULL,
    linha_de     TEXT NOT NULL,
    model        TEXT,
    created_at   TEXT NOT NULL
);

-- Versionado por sessão: o dossiê atual é o da maior `session_id`.
CREATE TABLE dossie (
    session_id INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    texto_de   TEXT NOT NULL,
    created_at TEXT NOT NULL
);

INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES
('livre', 2,
 'Refactor 2026-10-16: sem agenda do Anki (nada de alvo de producao no prompt); a tutora vira professora particular que CORRIGE explicitamente (Kleine Korrektur, ate 3 por fala, com o porque em uma frase); memoria = dossie + resumo da ultima sessao (detalhado), penultima (curto) e antepenultima (uma linha).',
 date('now')),
('dois_blocos', 10,
 'Refactor 2026-10-16: sem agenda do Anki; correcao explicita (Kleine Korrektur) fora da missao, recast discreto so dentro da missao (simulacao) com debriefing depois; drill corrige erro alheio a tarefa explicitamente; memoria = dossie + resumos das 3 ultimas sessoes; portao de objectives_met continua.',
 date('now'));

-- Os eixos do Anki (produção, partição A/B, gate de card) e os da memória por
-- fatos saem do REGISTRO: nenhuma tela os mostra mais. As views ficam.
DELETE FROM metric_axes WHERE axis IN (
    'vivos', 'vivos_ancorados', 'vivos_sem_eco', 'rejeitados_pelo_gate',
    'violacao_de_a', 'cobertura_de_b', 'reencontro_por_dominio',
    'memoria_precisao', 'memoria_promocao');

DROP VIEW IF EXISTS v_violacao_de_a_itens;
DROP VIEW IF EXISTS v_violacao_de_a;
DROP VIEW IF EXISTS v_conjunto_b;
DROP VIEW IF EXISTS v_eixo_gate;
DROP VIEW IF EXISTS v_eixo_vivos_ancorado;
DROP VIEW IF EXISTS v_eixo_vivos_sem_eco;
DROP VIEW IF EXISTS v_eixo_vivos;
DROP VIEW IF EXISTS v_memoria_precisao;
DROP VIEW IF EXISTS v_memoria_promocao;
DROP VIEW IF EXISTS v_reencontro_por_dominio;
DROP VIEW IF EXISTS v_producao_eco;
DROP VIEW IF EXISTS v_fila_de_cards;
DROP VIEW IF EXISTS v_agenda;
DROP VIEW IF EXISTS v_colecao;
DROP VIEW IF EXISTS v_memoria;
