-- Fase 2, F2.7. Confiança por segmento do ASR, e o motivo gravado na linha.
--
-- O `verbose_json` do Groq expõe `avg_logprob`, `no_speech_prob` e
-- `compression_ratio` por segmento — mas SÓ quando se pede
-- `timestamp_granularities[]=segment`. A C2 de produção pedia `word` sozinho, e
-- com `word` o array `segments` volta vazio. O campo nunca esteve ausente da
-- API; estava ausente do nosso pedido (F2.3/V-1, 2026-08-05).
--
-- Verificado na API real em 2026-08-05: pedir `word` E `segment` na MESMA
-- chamada funciona (HTTP 200, 10 `words` e 1 `segment` no mesmo payload). Nada
-- se perde ao ganhar a confiança — não foi preciso largar `word`.
--
-- Os TRÊS campos são gravados, mesmo `no_speech_prob` sendo inútil hoje (0,000
-- nos 37 segmentos da sessão 6). Custo zero agora; daqui a seis meses ninguém
-- vai querer refazer 37 chamadas para redescobrir isso.
--
-- === C-14: o filtro MARCA, NÃO APAGA ======================================
-- Nenhuma linha de `asr_transcripts` ou `asr_divergences` é deletada ou omitida
-- por baixa confiança. Isso é I-3: divergência é o único sinal gratuito de
-- pronúncia que existe, e suprimi-la é apagar o dado. O que muda é a
-- ELEGIBILIDADE para o cálculo de `engines_agree`, e a razão fica na linha.

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------ asr_transcripts
-- Confiança que a engine reportou. NULL = a engine não reporta (o Gemini não
-- reporta) ou a linha é anterior à 0009. NULL não é "confiança boa".
ALTER TABLE asr_transcripts ADD COLUMN avg_logprob REAL;
ALTER TABLE asr_transcripts ADD COLUMN no_speech_prob REAL;
ALTER TABLE asr_transcripts ADD COLUMN compression_ratio REAL;

-- Por que esta transcrição não conta como segunda escuta. NULL = conta.
-- A linha CONTINUA existindo e continua legível; só não entra no cálculo.
ALTER TABLE asr_transcripts ADD COLUMN excluded_reason TEXT
    CHECK (excluded_reason IS NULL OR excluded_reason IN ('avg_logprob'));

-- ---------------------------------------------------------- error_events
-- POR QUE `engines_agree` ficou no valor em que ficou. Deliberadamente uma
-- coluna nova, e NÃO um terceiro `confidence_tier`: criar tier novo é mudança
-- de contrato, e a Fase 2 já tem escopo demais (decisão do Bruno, 2026-08-05).
-- Se o terceiro tier fizer falta depois, ele entra na Fase 3 com este dado na
-- mão em vez de com uma hipótese.
--
--   acordo             as duas engines ouviram o mesmo áudio
--   discordancia       as duas ouviram fala, e ouviram coisas diferentes
--   c2_desqualificada  a C2 não estava ouvindo (avg_logprob abaixo do limiar)
--   sem_segunda_engine não houve transcript da engine 1 para este segmento
--
-- `confidence_tier` e as duas CHECK de I-2 ficam INTOCADAS: uma engine
-- desqualificada deixa UMA escuta, não duas, e promover morfologia com uma
-- escuta só é exatamente o que I-2 proíbe.
ALTER TABLE error_events ADD COLUMN agreement_basis TEXT
    CHECK (agreement_basis IS NULL OR agreement_basis IN (
        'acordo', 'discordancia', 'c2_desqualificada', 'sem_segunda_engine'));
