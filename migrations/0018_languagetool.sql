-- Fase 3, F3.6. LanguageTool — a etapa 1 do §9, e a coluna que a 0005 previu.
--
-- A 0005 dropou `error_log` e deixou escrito, literalmente: «Se a Fase 2
-- concluir que a coluna `source` do LanguageTool importa, ela volta como
-- ALTER em `error_events`, não como uma segunda tabela». É o que esta faz.
--
-- === Por que `source` importa, e por que NÃO é `confidence_tier` ========
--
-- O §9 chama o LanguageTool de "determinístico, sem alucinação", e é verdade
-- SOBRE O TEXTO QUE ELE RECEBE. O texto que ele recebe é transcrição, e o
-- baseline §10 mediu que a melhor engine preserva 81,0% dos erros — 50% em
-- morfologia. Um apontamento do LT sobre palavra que o Whisper inventou é um
-- erro fantasma, apontado com toda a confiança do mundo.
--
-- Daí a separação: `source` diz QUEM apontou; `confidence_tier` continua
-- governado por I-2, que exige `engines_agree=1` para morfologia. Uma sigla
-- de regra não é uma segunda escuta do áudio. Se as duas colunas fossem uma,
-- o LT viraria uma forma de contornar I-2 sem ninguém decidir isso.
--
-- Default `llm`: as linhas que já existem foram todas apontadas pelo
-- avaliador, e é o valor verdadeiro para elas.
--
-- === `lt_matches`: por que TUDO é gravado, inclusive o que não mapeia ===
--
-- A taxonomia do §7 é fechada e enviesada para B2→C1 de propósito — não tem
-- categoria para concordância sujeito-verbo porque isso é A1/A2 e "polui o
-- sinal" (spec §7, literal). Então uma parte do que o LT acha simplesmente
-- não tem para onde ir, e isso é o resultado CERTO, não uma lacuna.
--
-- Descartar esses achados perderia duas coisas. A primeira é operacional: o
-- mapa por regra (`config/languagetool_mapping.yaml`) nasce vazio, e a lista
-- de regras não mapeadas por frequência é o que torna preenchê-lo mecânico
-- em vez de um exercício de adivinhar siglas. A segunda é que a taxa de não
-- mapeados é ela mesma um número — se 80% do que o LT acha não couber no §7,
-- o que isso diz é que ele está olhando outra coisa, e é melhor saber.
--
-- `excluded_reason` guarda a exclusão POR ESCRITO, por match. Mesma
-- disciplina do `asr_transcripts.excluded_reason` (F2.7, C-14): a linha fica,
-- o motivo fica, e nada some em silêncio.

PRAGMA foreign_keys = ON;

ALTER TABLE error_events ADD COLUMN source TEXT NOT NULL DEFAULT 'llm';

CREATE TABLE lt_matches (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   INTEGER NOT NULL REFERENCES sessions(id),
    -- Qual segmento do verbatim. O LT roda por segmento, não sobre a sessão
    -- colada: offsets sobre um texto concatenado não voltam para o áudio.
    segment_idx  INTEGER NOT NULL,
    rule_id      TEXT    NOT NULL,
    lt_category  TEXT    NOT NULL,
    message      TEXT,
    offset_chars INTEGER NOT NULL,
    length_chars INTEGER NOT NULL,
    -- O trecho literal. Mesma disciplina de I-1 e da CHECK de
    -- `production_events`: apontar sem o trecho é apontar sem prova.
    trecho       TEXT    NOT NULL,
    correction   TEXT,
    -- Categoria do §7, ou NULL. NULL com `excluded_reason` = ruído conhecido;
    -- NULL sem ele = regra que ainda não tem entrada no YAML.
    mapped_to    TEXT,
    excluded_reason TEXT
);

CREATE INDEX idx_lt_matches_session ON lt_matches(session_id, segment_idx);
CREATE INDEX idx_lt_matches_regra   ON lt_matches(rule_id);
