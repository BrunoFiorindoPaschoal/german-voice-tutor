-- 0050 — turno reconstruído do canal tem PROCEDÊNCIA, e ela não se apaga.
--
-- As sessões 16 e 17 aconteceram inteiras e não chegaram ao banco: o
-- travamento do `asyncio.run` (ver `tutor/session/parada.py`) matou o processo
-- entre o fim do pipeline e a gravação. Os dois WAV e o `live.jsonl` ficaram
-- em disco, e o Bruno decidiu reconstruir os turnos a partir do canal.
--
-- ### Por que uma coluna, e não um comentário em algum lugar
--
-- O canal nasceu declarado como **dica, nunca autoridade**: ele é o que a tela
-- desenhou, não o que o avaliador julgou. Um turno vindo dele não é a mesma
-- coisa que um turno vindo do coletor do backend, e as diferenças são
-- concretas, não filosóficas:
--
--   * `started_ms`/`ended_ms` do backend vêm do VAD local (D-4). O canal tem um
--     instante só, o da EMISSÃO do evento — que é o fim do turno, não o
--     começo. Ele é gravado em `started_ms` porque é o único relógio de sessão
--     que existe, e isso está errado por alguns segundos em todo turno.
--   * `raw` (o `LiveServerMessage`) não existe no canal e nunca vai existir.
--   * `audio_reproduzido_ms`, `audio_recebido_ms` e `texto_nao_falado` são do
--     `ContagemDeAudio`, que não sai no evento.
--   * O texto só entra no evento **enquanto há span de legenda aberto**
--     (F6.18). Antes do span, o canal sabe quantas palavras foram ditas e não
--     sabe quais. Esses turnos existem e não têm texto — e fingir que não
--     existiram mudaria a contagem de turnos da sessão.
--
-- Sem a coluna, daqui a seis meses esses turnos são indistinguíveis dos
-- outros, e qualquer eixo que os leia estará misturando duas procedências em
-- silêncio. É o 11º item do placar esperando para acontecer.
--
-- ### Três valores, nunca dois
--
-- `canal_sem_texto` é separado de `canal` pelo mesmo motivo que `desconhecida`
-- é separado de `acima_do_corte` no eixo de ancoragem (F6.1): «veio do canal» e
-- «veio do canal e nem texto tem» são perguntas diferentes, e colapsá-las faz
-- um zero parecer uma medição.

ALTER TABLE session_turns ADD COLUMN procedencia TEXT NOT NULL
    DEFAULT 'backend'
    CHECK (procedencia IN ('backend', 'canal', 'canal_sem_texto'));

-- Quantas palavras o canal contou num turno cujo texto não saiu do processo.
-- NULL para todo turno que tem texto — ali quem conta é `n_palavras(text_live)`,
-- e ter duas fontes para o mesmo número é como nasce a discordância silenciosa.
ALTER TABLE session_turns ADD COLUMN n_palavras_do_canal INTEGER
    CHECK (n_palavras_do_canal IS NULL OR n_palavras_do_canal >= 0);

-- A pergunta que qualquer leitura de eixo tem de poder fazer antes de somar:
-- esta sessão tem turno que não veio do backend?
--
-- É VIEW e não coluna materializada de propósito — derivada materializada que
-- ninguém refez é a 4ª baixa do F5.14.
CREATE VIEW v_procedencia_dos_turnos AS
SELECT s.id                                   AS session_id,
       count(t.id)                            AS turnos,
       sum(t.procedencia = 'backend')         AS do_backend,
       sum(t.procedencia = 'canal')           AS do_canal,
       sum(t.procedencia = 'canal_sem_texto') AS do_canal_sem_texto,
       -- O rótulo que a tela usa. `mista` não colapsa em nada, pelo mesmo
       -- argumento de `legenda_estado`: uma sessão meio reconstruída não é uma
       -- sessão reconstruída nem uma sessão normal.
       CASE
           WHEN count(t.id) = 0 THEN 'sem_turnos'
           WHEN sum(t.procedencia = 'backend') = count(t.id) THEN 'backend'
           WHEN sum(t.procedencia = 'backend') = 0 THEN 'canal'
           ELSE 'mista'
       END                                    AS procedencia
  FROM sessions s
  LEFT JOIN session_turns t ON t.session_id = s.id
 GROUP BY s.id;
