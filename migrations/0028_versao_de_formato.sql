-- Fase 5, bloco 2 — versão de formato de sessão. Pré-requisito de tudo que
-- muda o que a sessão FAZ.
--
-- ---------------------------------------------------------------------------
-- O problema
-- ---------------------------------------------------------------------------
-- `sessions.formato` aceita dois valores por CHECK e não tem versão. Um
-- `dois_blocos` v2 — outra tarefa, outro corte, outro conjunto de regras no
-- prompt — entra no banco com **o mesmo rótulo** do v1 e é agregado junto por
-- `v_quota_fala` sem nada na tela. Hoje custa zero porque só há uma sessão
-- `dois_blocos`; passa a custar na segunda, e os blocos 5, 6 e 7 desta fase
-- mudam exatamente isso.
--
-- ---------------------------------------------------------------------------
-- Inteiro incremental, e não hash das opções ativas
-- ---------------------------------------------------------------------------
-- O hash é atraente porque se mantém sozinho. E é errado aqui, por uma razão
-- de significado: a versão precisa dizer **"o formato mudou de um jeito que
-- torna os números incomparáveis"**, e isso é juízo humano, não função das
-- flags. Um hash subiria com uma flag cosmética (a legenda ao vivo do bloco 7,
-- por exemplo, se ela não mudasse a pedagogia) e recusaria agregar coisas que
-- SÃO comparáveis; e não subiria se a mudança fosse no texto do prompt, que é
-- justamente onde as mudanças desta fase moram.
--
-- O precedente do projeto é `latency_runs`: a config viaja explícita ao lado
-- das marcas e `latency compare` recusa. Aqui é o mesmo desenho, com o
-- changelog em `formato_versoes` — uma linha por versão, com o que mudou
-- escrito. Versão sem descrição do que mudou é um número que ninguém pode ler.
--
-- ---------------------------------------------------------------------------
-- Backfill: é a VERDADE, não suposição
-- ---------------------------------------------------------------------------
-- Sessões 1–8 rodaram no formato livre; a 9 é a única `dois_blocos`. As duas
-- viram v1 porque foram as primeiras de cada formato — não porque o default
-- calhou de ser 1.
--
-- ---------------------------------------------------------------------------
-- Os dois furos do `trg_bloco_exige_formato`
-- ---------------------------------------------------------------------------
-- **Furo 1 — só `BEFORE INSERT`.** `UPDATE sessions SET formato='livre'` numa
-- sessão com blocos passa, e a sessão aparece nos DOIS lados do experimento:
-- `v_quota_fala` a lê por `session_blocks`, `quota.controle()` a lê por
-- `formato='livre'`. **Fechado aqui**, com gatilho de UPDATE.
--
-- **Furo 2 — `dois_blocos` sem nenhum `session_blocks` é aceito**, apesar de o
-- comentário da 0022 chamar isso de «o pior dos dois mundos». Escolha:
-- **implementar a intenção, e no lugar onde ela é implementável — não como
-- gatilho.** Um gatilho é impossível sem constraint diferida: `runner.py` marca
-- `formato='dois_blocos'` ANTES da conversa e insere os blocos DEPOIS dela,
-- com minutos de distância, e uma sessão que aborte no meio fica legitimamente
-- nesse estado. Um gatilho ali derrubaria sessão honesta.
--
-- O que não pode acontecer não é o estado existir: é ele ser CONTADO. Então a
-- regra vive em `v_experimento`, que classifica cada sessão em `controle`,
-- `tratamento` ou `declarado_sem_blocos` — e a terceira não entra em nenhum
-- braço, com o motivo em coluna. O comentário da 0022 foi reescrito no arquivo
-- desta migration para dizer isso, em vez de descrever intenção não
-- implementada, que é dívida.

PRAGMA foreign_keys = ON;

-- ------------------------------------------------------------ changelog
-- Uma linha por versão de formato. A descrição não é decorativa: sem ela, a
-- recusa de agregar diz "v1 e v2 são diferentes" e ninguém sabe em quê.
CREATE TABLE formato_versoes (
    formato   TEXT    NOT NULL CHECK (formato IN ('livre', 'dois_blocos')),
    versao    INTEGER NOT NULL CHECK (versao >= 1),
    -- O que mudou em relação à versão anterior, e por que isso torna os
    -- números incomparáveis. 40 caracteres pelo mesmo motivo das legendas.
    mudou     TEXT    NOT NULL CHECK (length(mudou) >= 40),
    desde     TEXT    NOT NULL,
    PRIMARY KEY (formato, versao)
);

INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES
('livre', 1,
 'Formato original das sessoes 1-8: conversa livre com a agenda A x B, sem blocos declarados. E o CONTROLE do experimento do bloco 6 da Fase 4.',
 '2026-08-04'),
('dois_blocos', 1,
 'Formato da sessao 9: ~10 min de bloco de gramatica (tarefa com saida obrigatoria) e depois conversa livre. Fronteira ALVO, nao medida; sem orcamento de tarefas; sem bloco de aquecimento; sem marca de transicao.',
 '2026-08-07');

-- ------------------------------------------------------------ a coluna
ALTER TABLE sessions ADD COLUMN formato_versao INTEGER NOT NULL DEFAULT 1
    CHECK (formato_versao >= 1);

-- Backfill explícito. 1-8 `livre/v1`, 9 `dois_blocos/v1`.
UPDATE sessions SET formato_versao = 1;

-- ------------------------------------------------- furo 1: UPDATE do formato
CREATE TRIGGER trg_formato_nao_muda_com_blocos
BEFORE UPDATE OF formato ON sessions
WHEN NEW.formato <> 'dois_blocos'
 AND EXISTS (SELECT 1 FROM session_blocks b WHERE b.session_id = OLD.id)
BEGIN
    SELECT RAISE(ABORT, 'sessao com session_blocks nao pode virar livre — ela apareceria nos DOIS lados do experimento: v_quota_fala a leria pelos blocos e quota.controle() a leria pelo formato, e os dois numeros discordariam em silencio');
END;

-- E a versão não muda depois do fato: uma sessão rodou com o formato que rodou.
-- Mexer nisso depois reescreveria a história do experimento sem sintoma.
CREATE TRIGGER trg_versao_de_formato_e_imutavel
BEFORE UPDATE OF formato_versao ON sessions
WHEN NEW.formato_versao <> OLD.formato_versao
BEGIN
    SELECT RAISE(ABORT, 'formato_versao nao se altera depois da sessao: ela registra o que a sessao FEZ, e reescreve-la mudaria a que grupo os numeros ja medidos pertencem');
END;

-- E toda versão declarada tem de existir no changelog.
CREATE TRIGGER trg_versao_precisa_estar_no_changelog
BEFORE INSERT ON sessions
WHEN NOT EXISTS (SELECT 1 FROM formato_versoes v
                  WHERE v.formato = NEW.formato AND v.versao = NEW.formato_versao)
BEGIN
    SELECT RAISE(ABORT, 'formato/versao sem linha em formato_versoes: registre o que mudou antes de rodar a sessao, senao a versao vira um numero que ninguem consegue ler');
END;

-- ---------------------------------------------------------- v_experimento
-- Os dois braços, e a terceira coisa que não é braço nenhum.
CREATE VIEW v_experimento AS
SELECT s.id AS session_id, s.started_at, s.status, s.duration_s,
       s.formato, s.formato_versao,
       s.formato || '/v' || s.formato_versao AS formato_completo,
       (SELECT count(*) FROM session_blocks b WHERE b.session_id = s.id)
           AS n_blocos,
       (SELECT count(*) FROM session_turns t
         WHERE t.session_id = s.id AND t.speaker = 'user') AS n_turnos_bruno,
       CASE
         -- Furo 2 do gatilho da 0022, resolvido onde é resolvível: a sessão
         -- existe, e NÃO entra em braço nenhum.
         WHEN s.formato = 'dois_blocos'
          AND NOT EXISTS (SELECT 1 FROM session_blocks b WHERE b.session_id = s.id)
              THEN 'declarado_sem_blocos'
         -- O mesmo corte que `quota.controle()` faz, e pelo mesmo motivo: as
         -- sessões 1-4 têm zero turnos de usuário e a 5 tem três para 92 linhas
         -- da tutora. Incluí-las mediria a instrumentação daquele dia.
         WHEN (SELECT count(*) FROM session_turns t
                WHERE t.session_id = s.id AND t.speaker = 'user') < 5
              THEN 'instrumentacao_incompleta'
         WHEN s.formato = 'dois_blocos' THEN 'tratamento'
         ELSE 'controle'
       END AS braco,
       CASE
         WHEN s.formato = 'dois_blocos'
          AND NOT EXISTS (SELECT 1 FROM session_blocks b WHERE b.session_id = s.id)
              THEN 'sessao declarada dois_blocos sem nenhum session_blocks: o numero dela sairia igual ao do controle e pareceria resultado do tratamento'
         WHEN (SELECT count(*) FROM session_turns t
                WHERE t.session_id = s.id AND t.speaker = 'user') < 5
              THEN 'menos de 5 turnos de usuario gravados: mede a instrumentacao daquele dia, nao o formato'
       END AS motivo_excluida,
       (SELECT v.mudou FROM formato_versoes v
         WHERE v.formato = s.formato AND v.versao = s.formato_versao) AS mudou,
       0 AS monotonico,
       (SELECT legenda FROM metric_axes WHERE axis = 'experimento_dois_blocos')
           AS legenda
  FROM sessions s;

INSERT INTO metric_axes
    (axis, view_name, denominador, denominador_congelado, monotonico,
     legenda_obrigatoria, legenda, fonte) VALUES
('experimento_dois_blocos', 'v_experimento',
 'sessoes com >= 5 turnos de usuario, por formato E versao de formato', 0, 0, 1,
 'NAO agregue versoes diferentes de formato. dois_blocos/v1 e a sessao 9 e so ela: fronteira de bloco ALVO (nao medida), sem orcamento de tarefas, sem aquecimento, sem marca de transicao. Um dois_blocos/v2 mede outra coisa e a media dos dois nao mede nada. O braco de tratamento tem n=1, e o numero dele estava ERRADO ate a Fase 5 — a quota do bloco reportada era 23,8 % sobre uma janela declarada que continha 534 s de conversa livre; o drill de fato deu 13,1 %. Sessao dois_blocos sem session_blocks NAO entra em braco nenhum: sai como declarado_sem_blocos, com motivo.',
 'F5.2');
