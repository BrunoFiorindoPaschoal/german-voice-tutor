-- v10.5 (2026-10-17, pedido do Bruno depois da sessão 1): depois da
-- «Kleine Korrektur» a tutora pede que ele repita a frase certa e só segue o
-- assunto quando ele acerta; a resposta é falada num fluxo só, sem quebra de
-- linha (na sessão 1 os blocos de correção que começavam com quebra de linha
-- saíram na legenda e não no áudio, 4 de 5).
INSERT INTO formato_versoes (formato, versao, mudou, desde) VALUES
('livre', 3,
 'v10.5: depois da Kleine Korrektur pede a repeticao da frase certa e so continua o assunto quando ele acerta; resposta falada sem quebra de linha (sessao 1: correcao so na legenda).',
 date('now')),
('dois_blocos', 11,
 'v10.5: na conversa (fora do drill e do role-play da missao) a Kleine Korrektur pede repeticao da frase certa e so continua quando ele acerta; resposta falada sem quebra de linha.',
 date('now'));
