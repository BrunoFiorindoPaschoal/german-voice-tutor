-- Fase 6, bloco 8. O perfil em view, com o que ele NÃO valida escrito junto —
-- e com um achado que não estava no enunciado.
--
-- === O que a auditoria do bloco 8 achou, item 1: não há validação nenhuma ==
-- O enunciado pedia que a edição fosse "pela API de perfil existente, com
-- validação dela". Não existe API e não existe validação: o upsert morava
-- inline dentro de `tutor profile --set` (`tutor/cli/main.py`), era um
-- `INSERT ... ON CONFLICT` cru, e aceita **qualquer chave com qualquer
-- string**. Sem esquema de chaves, sem tipo, sem tamanho.
--
-- O enunciado dizia: se um campo não tiver validação hoje, NÃO invente uma —
-- diga quais aceitam qualquer string. A resposta é mais larga que a pergunta:
-- **todos os campos aceitam qualquer string, e a lista de campos também é
-- livre.** Digitar `formacaoo` cria uma chave nova, em silêncio, e o prompt
-- passa a montar sem a linha que ele esperava.
--
-- === Item 2: DUAS das nove chaves gravadas são MORTAS =====================
-- `prompt._perfil_de()` lê SETE chaves. As outras duas que existem no banco —
-- `lingua_materna` e `objetivo_nivel` — não são lidas por ninguém: o prompt
-- diz «Muttersprache Portugiesisch (Brasilien). Niveau B2, Ziel C1.» em prosa
-- HARDCODED, três linhas acima de onde leria as chaves. Editá-las pelo
-- `tutor profile --set` grava a linha, imprime a tabela com o valor novo, e
-- **não muda uma palavra do que o tutor recebe**.
--
-- Isso não é a mesma coisa que uma chave com erro de digitação, e por isso a
-- view tem TRÊS estados e não dois:
--
--   `lida`         — o prompt monta uma linha com ela (7)
--   `ignorada`     — existe, tem valor plausível, e o prompt a ignora porque
--                    diz a mesma coisa em prosa fixa (2)
--   `desconhecida` — ninguém a lê e ninguém a escreveu de propósito (0 hoje)
--
-- Dois estados fariam `lingua_materna` e `formacaoo` saírem iguais, e são
-- coisas diferentes: uma é decisão antiga de quem escreveu o prompt, a outra é
-- erro de digitação. É a forma do F6.1 outra vez — `desconhecida` não vira
-- `ancorado` por arredondamento.
--
-- **Nada foi consertado.** Fazer o prompt ler as duas é mexer no prompt do
-- tutor, o que o §D desta rodada proíbe e o que sobe `formato_versao`. O que
-- esta rodada faz é a tela dizer, ao lado do campo, que editá-lo não tem
-- efeito. `tests/test_gui_perfil.py` amarra a lista de sete ao código-fonte de
-- `_perfil_de`, para a view e o prompt não divergirem em silêncio no dia em
-- que alguém acrescentar a oitava.
--
-- === Por que a tela nasce cega ============================================
-- `objetivo_carreira` = «Bewerbungsgespräch für Praktikum bzw.
-- Werkstudentenstelle». O perfil inteiro é prosa alemã, e C-F4-4 vale sobre
-- ele como vale sobre a agenda. O `reveal` fica do lado da leitura
-- (`tutor/ui/read.py`), nunca desta view: view que já viesse mascarada daria
-- dois caminhos para o mesmo dado, e um deles ficaria para trás.

PRAGMA foreign_keys = ON;

CREATE VIEW v_profile AS
SELECT p.key,
       p.value,
       p.updated_at,
       length(p.value) AS n_caracteres,
       CASE
         WHEN p.key IN ('formacao', 'vida_alemanha', 'interesses_tecnicos',
                        'interesses_academicos', 'interesses_lazer',
                        'objetivo_carreira', 'registro')      THEN 'lida'
         WHEN p.key IN ('lingua_materna', 'objetivo_nivel')   THEN 'ignorada'
         ELSE                                                      'desconhecida'
       END AS uso_no_prompt,
       -- A legenda viaja com o dado, não com a tela. Uma tela que a
       -- escrevesse por conta própria seria a segunda definição de "campo
       -- livre", e a segunda definição é a que diverge em silêncio.
       'Nenhum campo do perfil tem validacao: o upsert aceita qualquer chave '
       || 'com qualquer string e ninguem recusa nada. `lida` = o prompt monta '
       || 'uma linha com ela. `ignorada` = o prompt diz a mesma coisa em prosa '
       || 'HARDCODED e nunca le a chave, entao editar nao muda nada. '
       || '`desconhecida` = ninguem a le e provavelmente e erro de digitacao. '
       || 'Nada disso foi consertado: mexer no prompt sobe formato_versao.'
       AS legenda
  FROM profile p;
