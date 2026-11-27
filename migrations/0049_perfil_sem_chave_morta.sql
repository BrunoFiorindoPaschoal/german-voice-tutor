-- Bloco 25 — as duas chaves mortas do perfil deixaram de ser mortas.
--
-- A 0044 achou o defeito e o declarou sem consertar, com a razão escrita:
-- «Fazer o prompt ler as duas é mexer no prompt do tutor, o que o §D desta
-- rodada proíbe e o que sobe `formato_versao`.» O bump veio agora, pelo fim da
-- sessão (0048), e o diário do projeto marcava estes dois campos para o próximo bump
-- «seja ele qual for». É este.
--
-- `prompt._perfil_de()` passa a ler `lingua_materna` e `objetivo_nivel` no
-- lugar da prosa hardcoded. São NOVE `lida` e ZERO `ignorada`.
--
-- ### O estado `ignorada` FICA na view, e isso é de propósito
--
-- Tirá-lo deixaria a próxima chave morta cair em `desconhecida`, que é o
-- balde do erro de digitação — e a 0044 gastou trinta linhas explicando por
-- que as duas coisas não podem sair iguais: uma é decisão antiga de quem
-- escreveu o prompt, a outra é dedo trocado. É a forma do F6.1: `desconhecida`
-- não vira outra coisa por arredondamento, e um estado hoje vazio não é um
-- estado que sobra.
--
-- Hoje `ignorada` tem contagem zero. Isso é resultado, não ausência.

PRAGMA foreign_keys = ON;

DROP VIEW IF EXISTS v_profile;

CREATE VIEW v_profile AS
SELECT p.key,
       p.value,
       p.updated_at,
       length(p.value) AS n_caracteres,
       CASE
         WHEN p.key IN ('formacao', 'vida_alemanha', 'interesses_tecnicos',
                        'interesses_academicos', 'interesses_lazer',
                        'objetivo_carreira', 'registro',
                        -- Bloco 25: as duas que a 0044 marcou como `ignorada`.
                        'lingua_materna', 'objetivo_nivel')   THEN 'lida'
         ELSE                                                      'desconhecida'
       END AS uso_no_prompt,
       -- A legenda viaja com o dado, não com a tela. Uma tela que a
       -- escrevesse por conta própria seria a segunda definição de "campo
       -- livre", e a segunda definição é a que diverge em silêncio.
       'Nenhum campo do perfil tem validacao: o upsert aceita qualquer chave '
       || 'com qualquer string e ninguem recusa nada — isso NAO foi consertado. '
       || '`lida` = o prompt monta uma linha com ela, e desde o bloco 25 sao as '
       || 'nove. `ignorada` = o prompt diria a mesma coisa em prosa HARDCODED e '
       || 'nunca leria a chave; estava em 2 (`lingua_materna`, `objetivo_nivel`) '
       || 'e hoje esta em ZERO, o que e resultado e nao ausencia — o estado fica '
       || 'para a proxima chave morta nao cair no balde do erro de digitacao. '
       || '`desconhecida` = ninguem a le e provavelmente e erro de digitacao.'
       AS legenda
  FROM profile p;
