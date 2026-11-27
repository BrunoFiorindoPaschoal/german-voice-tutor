-- Fase 2, F2.6. O campo passa a declarar o que mede.
--
-- `long_pause_count` e `mean_pause_ms` saem do MESMO conjunto de intervalos: o
-- silêncio entre dois segmentos consecutivos do VAD, descontados os que contêm
-- fala do tutor. E esse conjunto NÃO É hesitação.
--
-- A prova é o piso: dos 78 intervalos da sessão 6, o MENOR mede exatamente
-- 280 ms — que é `stop_secs`. Não é coincidência, é construção: o VAD só fecha
-- um segmento depois de 280 ms de silêncio, então nenhum intervalo entre
-- segmentos pode ser menor do que isso. Toda hesitação mais curta que 280 ms
-- foi absorvida DENTRO do segmento e nunca virou intervalo. O que sobra é
-- silêncio entre turnos.
--
-- Deixar o nome como estava era garantir que a Fase 4 plotasse "hesitação"
-- sobre uma série que nunca mediu hesitação. Hesitação intra-turno de verdade
-- exige olhar dentro do segmento (energia/VAD em janela fina) e é FASE 3 —
-- registrada como dívida no fechamento desta fase, não tentada aqui.
--
-- `vad_config` já gravava `stop_secs` ao lado da métrica desde a 0004, que é o
-- que torna as sessões comparáveis depois que a Fase 3 mexer no VAD.
--
-- Reversível: dois `ALTER TABLE ... RENAME COLUMN` de volta.

PRAGMA foreign_keys = ON;

ALTER TABLE fluency_metrics RENAME COLUMN long_pause_count
                                      TO inter_turn_silence_count;
ALTER TABLE fluency_metrics RENAME COLUMN mean_pause_ms
                                      TO mean_inter_turn_silence_ms;
