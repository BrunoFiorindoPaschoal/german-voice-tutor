-- Fase 3, F3.1. Latência DECOMPOSTA por etapa (C-F3-4), nunca só o total.
--
-- Este bloco não otimiza nada. Ele existe porque o critério desta fase é um
-- número contínuo que se melhora piorando o produto, e a medida tem de vir
-- antes da otimização — senão não há como distinguir "ficou rápido" de
-- "ficou ruim".
--
-- === Por que DUAS tabelas, e por que a de baixo guarda INSTANTE ==========
-- `latency_marks` grava o carimbo bruto de cada etapa, não o delta. Delta é
-- derivado, e derivado calculado na hora da escrita congela a definição: se
-- amanhã uma etapa nova entrar no meio (o barge-in do bloco 4 vai colocar
-- uma), as sessões antigas continuam legíveis. Com delta gravado, elas
-- viravam números incomparáveis sem avisar.
--
-- `latency_runs` carrega a configuração que o C-F3-3 exige: commit, modelo,
-- voz, dispositivo, host API, taxa. Um número de latência sem isso ao lado
-- não existe — e o C-F3-12 diz que trocar qualquer um deles invalida o
-- baseline inteiro. A tabela é o que torna essa regra verificável em vez de
-- combinada.
--
-- === A DESCOBERTA que muda a leitura do orçamento =======================
-- Medido no wheel instalado (`pipecat 1.7.0`), não suposto:
--
--   `GeminiLiveLLMSettings.vad` tem default `None` (`gemini_live/llm.py:528`)
--   e o projeto nunca o define. Daí `_vad_disabled = False` (`:639`), e daí
--   duas consequências:
--
--   1. `_send_user_audio` transmite o áudio CONTINUAMENTE (`:1469`), sem
--      janela de atividade;
--   2. `activity_start`/`activity_end` NUNCA são enviados (`:803`, `:816`,
--      ambos sob `if self._vad_disabled`), e nenhum `realtime_input_config`
--      é montado (`:1194`, sob `if vad_params:`).
--
-- Ou seja: **quem decide o fim do turno é o VAD do servidor do Gemini**, com
-- os defaults dele. O Silero local (D-4) roda, e o que ele produz é
-- observação — `vad_segments`, fluência, e o âncora desta medição. Ele NÃO é
-- o gatilho da resposta.
--
-- Consequência direta sobre o C-F3-11: cortar `stop_secs = 0,28` **não
-- ganharia um milissegundo** de voz-a-voz. O que aquele valor custa é o
-- atraso com que o NOSSO observador percebe o fim da fala, e é por isso que
-- ele entra aqui como duas marcas separadas (`vad_user_stopped`, corrigido,
-- e `vad_user_stopped_decided`, bruto): a diferença entre as duas É o piso do
-- observador, medido, e não uma parcela do caminho crítico.
--
-- O `stop_secs` continua congelado. O que muda é o motivo: não é que ele seja
-- caro demais para mexer — é que mexer nele não compra latência nenhuma.
--
-- === O que NÃO dá para medir daqui ======================================
-- `first_audible_sample` do C-F3-4 não é observável dentro do processo. O que
-- se observa é a entrega ao PortAudio (`device_first_audio`); o que vem
-- depois — buffer do driver, MME, A2DP do JBL — só se mede por captura de
-- volta, e isso é o harness do bloco 2. A parcela aparece no relatório com o
-- nome dela e a palavra NÃO MEDIDA, em vez de sumir da conta.

PRAGMA foreign_keys = ON;

CREATE TABLE latency_runs (
    id                   INTEGER PRIMARY KEY,
    session_id           INTEGER NOT NULL REFERENCES sessions(id),
    -- C-F3-3: sem commit, o número não é reproduzível.
    git_commit           TEXT,
    backend              TEXT NOT NULL,
    -- C-F3-12: modelo e voz invalidam o baseline se mudarem. Ficam aqui para
    -- que a comparação entre duas rodadas possa RECUSAR-SE a acontecer.
    model                TEXT,
    voice                TEXT,
    language             TEXT,
    -- Áudio: nome E host API, porque o mesmo dispositivo aparece quatro vezes
    -- com capacidades diferentes, e a saída sob MME e sob WASAPI são medições
    -- distintas (F1.4). Sem o host API gravado, duas linhas iguais no nome
    -- seriam comparadas como se fossem a mesma coisa.
    in_device            TEXT,
    in_host_api          TEXT,
    in_sample_rate       INTEGER,
    out_device           TEXT,
    out_host_api         TEXT,
    out_sample_rate      INTEGER,
    pipeline_sample_rate INTEGER,
    -- Silero local. Observador, não gatilho — ver o cabeçalho.
    vad_start_secs       REAL,
    vad_stop_secs        REAL,
    vad_confidence       REAL,
    -- 1 = o fim de turno é decidido pelo VAD do SERVIDOR (estado de hoje).
    -- Existe como coluna, e não como comentário, porque no dia em que o
    -- projeto passar a mandar `activity_end` as duas rodadas terão de ser
    -- comparáveis — e a diferença tem de estar no dado, não na memória.
    server_vad           INTEGER NOT NULL CHECK (server_vad IN (0, 1)),
    -- C-F3-8: o mixer entra na conta porque a proposta de removê-lo exige
    -- medição, e a medição precisa saber se ele estava ligado.
    keepalive_mixer      INTEGER NOT NULL CHECK (keepalive_mixer IN (0, 1)),
    nota                 TEXT,
    created_at           TEXT NOT NULL
);

CREATE INDEX idx_latency_runs_session ON latency_runs(session_id);

CREATE TABLE latency_marks (
    id        INTEGER PRIMARY KEY,
    run_id    INTEGER NOT NULL REFERENCES latency_runs(id),
    -- Um ciclo = uma resposta falada da tutora. É a unidade do voz-a-voz.
    cycle_idx INTEGER NOT NULL,
    stage     TEXT NOT NULL CHECK (stage IN (
        -- Silero local confirmou INÍCIO de fala, já descontado `start_secs`.
        'vad_user_started',
        -- Silero local confirmou FIM de fala, já descontado `stop_secs`:
        -- a melhor estimativa de quando o Bruno de fato parou. É o t=0 do
        -- voz-a-voz.
        'vad_user_stopped',
        -- O instante em que o Silero DECIDIU. A diferença para a linha de
        -- cima é exatamente `stop_secs`, e ela está aqui para que o piso do
        -- observador seja um número medido e não uma constante citada.
        'vad_user_stopped_decided',
        -- 1º `TTSAudioRawFrame` empurrado pelo serviço da Live: o primeiro
        -- byte de áudio da tutora chegando pelo websocket. NÃO existe
        -- "primeiro token do LLM" separado de "primeiro byte de TTS" neste
        -- caminho — o modelo é native-audio e gera a fala ele mesmo
        -- (`llm.py:1815-1823`, `TTSStartedFrame` e o áudio no mesmo ponto).
        'server_first_audio',
        -- 1º `TTSTextFrame`: a transcrição de saída. Vem em mensagem
        -- separada do servidor e pode chegar depois do áudio.
        'server_first_text',
        -- 1º chunk de fato entregue ao PortAudio. Fica DEPOIS do
        -- `transport.output()`, onde o `BaseOutputTransport` só empurra o
        -- frame adiante se `write_audio_frame` devolveu verdadeiro
        -- (`base_output.py:906-915`).
        'device_first_audio',
        -- `BotStartedSpeakingFrame` do transporte.
        'bot_started_speaking',
        -- Último áudio do ciclo e fim da fala. Servem para o comprimento do
        -- turno da tutora, que é uma das três contra-regressões do bloco 2.
        'server_last_audio',
        'bot_stopped',
        -- A tutora começou a falar enquanto o Silero ainda via fala aberta.
        -- Hoje isso é ruído a registrar; no bloco 4 vira o sinal de
        -- barge-in espúrio.
        'bot_audio_durante_fala'
    )),
    -- Milissegundos desde o t0 da sessão. Inteiro, e relativo: relógio de
    -- parede absoluto por marca só serviria para descobrir que o Windows
    -- ajustou a hora no meio.
    t_ms      INTEGER NOT NULL,
    -- Primeira ocorrência vence. Uma etapa que se repete dentro do ciclo não
    -- é uma etapa nova, e sobrescrever faria a mediana andar sozinha.
    UNIQUE (run_id, cycle_idx, stage)
);

CREATE INDEX idx_latency_marks_run ON latency_marks(run_id, cycle_idx);
