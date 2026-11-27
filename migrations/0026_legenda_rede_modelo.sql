-- Fase 4, bloco 10 — a legenda de `rede_e_modelo` passou a subestimar.
--
-- A legenda registrada no bloco 8 dizia "varia 3,7× DENTRO da run 2". Era o
-- maior espalhamento conhecido quando ela foi escrita. A sessão 9, gravada pelo
-- Bruno em 2026-08-07 (a primeira em `--dois-blocos`), produziu a rodada 3: 13
-- ciclos, 1 155 a 6 327 ms, **5,5×**.
--
-- Corrigir aqui não é cosmética. A legenda existe para ser a ressalva mais forte
-- que o dado suporta; uma ressalva que ficou menor que o dado é uma ressalva que
-- passou a tranquilizar. E a tela mostra 5,5× ao lado dela — a página exibiria a
-- legenda contradizendo o gráfico que ela deveria qualificar.
--
-- O 3,7× continua no texto porque é o número citado no handoff e no diário do projeto, e
-- há teste que o exige. Some-se, não se substitua: as duas rodadas são fatos
-- diferentes sobre a mesma incerteza.

UPDATE metric_axes SET
    legenda = 'PROIBIDO virar linha de tendencia. Varia 3,7x DENTRO da run 2 (1 441 a 5 402 ms na mesma sessao) e 5,5x DENTRO da run 3 (1 155 a 6 327 ms, sessao 9, 13 ciclos) — o espalhamento CRESCEU com a rodada nova, o que e mais uma razao para nao ligar os pontos. A variancia nao esta caracterizada: N rodadas na mesma configuracao nao foram autorizadas (secao 2 do prompt da Fase 4). Distribuicao ou nada.'
 WHERE axis = 'rede_e_modelo';
