-- Fase 3, F3.5. Hesitação INTRA-TURNO — a que o `inter_turn_silence_ms` nunca
-- mediu, e não por descuido: por construção.
--
-- O F2.6 já tinha documentado o porquê. O piso dos 78 intervalos da sessão 6 é
-- exatamente 280 ms = `stop_secs`, porque o VAD só fecha um segmento depois de
-- 280 ms de silêncio. Toda hesitação mais curta fica DENTRO do segmento e
-- nunca vira intervalo. `fluency_metrics.mean_inter_turn_silence_ms` mede
-- silêncio entre turnos e é o que ela declara medir; esta tabela é a outra.
--
-- === Tabela separada, e não colunas em `fluency_metrics` ================
--
-- Porque a PROVENIÊNCIA é outra. `fluency_metrics` mistura duas origens e já
-- carrega `computed_from` e `text_metrics_from` para não mentir sobre metade
-- de si (migration 0008). Uma terceira origem — duas passadas offline de
-- Silero sobre o `user_raw.wav`, com dois limiares — precisaria de uma
-- terceira coluna de proveniência e de limiares próprios na mesma linha.
--
-- E há a diferença de ciclo de vida: fluência sai da sessão e não se
-- recalcula sem `--recompute`; isto se recalcula à vontade, porque o áudio em
-- disco não muda. `config` guarda os limiares de CADA cálculo, e é o que
-- impede comparar duas medições com `min_ms` diferentes achando que são uma.
--
-- === A faixa que esta métrica vê: piso sim, teto NÃO ====================
--
-- O piso é `min_ms`, é escolha, e NÃO É CALIBRADO: 150 ms são ~5 quadros do
-- Silero a 16 kHz, não um número medido contra fala rotulada. Está em
-- `config.NAO_CALIBRADO` para que ninguém o cite como medido.
--
-- O TETO NÃO EXISTE, e o registro disto é o achado do bloco. A primeira
-- versão declarava `[min_ms, stop_secs)` = [150, 280) ms, com o argumento de
-- que acima de `stop_secs` o turno fecha. Plausível, e refutado pela própria
-- medição: a sessão 7 devolve p90 de 413 ms e pausas de 480 e 544 ms dentro
-- de falas — 4 das 28 acima do suposto teto.
--
-- A causa é a máquina de estados. A passada grossa só fecha depois de NOVE
-- quadros CONSECUTIVOS abaixo do limiar; um blip de voz de 1 a 5 quadros no
-- meio do vão zera esse contador (a fala continua aberta) e é curto demais
-- para reabrir a passada fina, que exige `start_secs` acima do limiar. O que
-- `stop_secs` limita é silêncio CONTÍGUO — e pausa real raramente é contígua:
-- tem respiração, sílaba fraca, ruído de boca.
--
-- Daí `config.maxima_observada_ms` e `config.acima_do_stop_secs`: sem teto
-- teórico, o máximo medido é a única coisa que diz até onde a métrica foi.
--
-- === O que esta tabela NÃO autoriza ====================================
--
-- Nada aqui filtra. C-F3-10 / C-9: nenhum limiar destes rejeita segmento,
-- descarta transcript ou muda a pauta. É número para olhar. No dia em que
-- alguém quiser que ele decida alguma coisa, precisa antes de fixture
-- rotulada pelo Bruno — como a do V-3.
--
-- E não se soma com `filler_ratio`. Aquela é hesitação PREENCHIDA ("äh",
-- "ähm"), sai do verbatim do avaliador; esta é hesitação SILENCIOSA. São
-- complementares, e somá-las inventaria um número que ninguém mediu.

CREATE TABLE hesitation_metrics (
    session_id         INTEGER PRIMARY KEY REFERENCES sessions(id),
    n_pausas           INTEGER NOT NULL,
    mediana_ms         REAL,
    p90_ms             REAL,
    -- Denominador da taxa: tempo de FALA, não de parede. Mesmo cuidado do
    -- `words_per_minute` do F1.4 — com o relógio de parede, uma sessão
    -- silenciosa teria taxa artificialmente baixa.
    fala_total_ms      INTEGER NOT NULL,
    n_falas            INTEGER NOT NULL,
    por_minuto_de_fala REAL,
    -- Os limiares das DUAS passadas, mais `NAO_CALIBRADO` e o que a métrica
    -- mede. Sem isto a linha é um número sem definição.
    config             TEXT    NOT NULL,
    computed_at        TEXT    NOT NULL
);
