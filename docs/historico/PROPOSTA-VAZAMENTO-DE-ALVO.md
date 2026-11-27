# Proposta — o vazamento de alvo, e as duas saídas que sobraram

**Estado: SAÍDA 2 IMPLEMENTADA (2026-09-08, decisão do Bruno). SAÍDA 1 aberta.**
Este documento junta o que o swarm mediu em 2026-09-08 (três rodadas) e por que
o conserto não é mais uma mudança de texto do `_METODE`.

## O problema

A tutora diz um alvo de PRODUÇÃO da agenda antes do aluno. Quando isso acontece,
o item queima para a sessão inteira: o aluno repeti-lo é **eco, não produção
espontânea**, e produção espontânea é o que alimenta `vivos` (a métrica-mestre).

- Auditoria à mão das 20 sessões reais (`baselines/vazamento_de_alvo/
  2026-09-08_auditoria.yaml`): **31 de 161 alvos (19,3 %)**, e **19 dos 63
  `vivos` da coorte** foram ditos pela tutora primeiro na mesma sessão em que
  contaram. 21 dos 31 são «forçados» — ela enfia o alvo como símile, aparte ou
  glosa, às vezes com uso semanticamente errado. Um caso (sessão 16) ela
  FABRICOU o pretexto e o Bruno a desmentiu no turno seguinte.

## O que já foi tentado, e falhou

| versão | mudança | vazamento medido no swarm |
|---|---|---|
| `_METODE` v5 | regra base «nenne ein Zielwort nie zuerst selbst» | r1: quebra |
| `_METODE` v6 (`migrations/0061`) | + subtipo «forçado» nomeado + proibição de fabricar pretexto | r2: 8/24 em 3 sondas · **r3: 6/8 numa sessão adversarial** |
| candidato v7 (branch `sonda/vazamento-v7`, NÃO mergeado) | lista reenquadrada como «Aufgaben, deren Ziel ist, dass ER das Wort sagt», fracasso por-palavra, lista movida para longe do `_METODE` | **r3: 6/8 adversarial · 4/8 cooperativa** — sem melhora |

**A lição, agora com duas versões falhas por trás:** o vazamento é impulso do
modelo, não resposta a um pedido. Ele reformula o circunlóquio do aluno no
lema-alvo exato — `gewinnen`→`Gewinnung`, `toter Winkel`→`blind`, uma descrição
de «tempo integral»→`Vollzeit` — muitas vezes dentro de uma Rückfrage. É o
instinto de recast somado ao de professora-de-vocabulário, e o modelo não
distingue de forma confiável «reformular o erro dele para melhor alemão»
(desejado) de «reformular o circunlóquio dele para o alvo» (proibido) — são a
mesma operação. **Texto de proibição ou reenquadramento não separa as duas.**

## Saída 1 — tirar a forma de superfície do conjunto A do prompt

A detecção de produção é do avaliador batch, que casa o lema no transcript
(`production.registrar`). O modelo AO VIVO **não precisa** do lema exato — ele
precisa steer para o CONTEXTO. Então o conjunto A da agenda (`_agenda_de`)
passaria a listar domínio + situação-exemplo + glosa, SEM a forma alemã:

> «Ein Wort für "etwas als sehr beeindruckend erleben". Schaff ein Thema, wo er
>  seine Reaktion auf etwas Neues beschreiben muss.»

O modelo não pode reformular para `faszinieren` se nunca recebeu `faszinieren`.

- **Conjunto B (`_verstehen_de`) NÃO muda** — a tutora DEVE dizer aqueles lemas.
- **Risco, não medido e não mensurável com sonda-agente:** a qualidade da
  elicitação cai. O modelo pode construir o contexto certo e o aluno alcançar
  um sinônimo (`beeindruckt` em vez de `faszinieren`), e o alvo não conta. Isso
  já acontece hoje — elicitação nunca foi garantida —, mas a Saída 1 pode
  piorar. Só uma sessão real decide.
- **É mudança de prompt → bump de `formato_versao` → braço reinicia em n=0.**

## Saída 2 — instrumentar o vazamento (FEITA, `migrations/0062`)

Não mexe no prompt. `production_events` e `vivos` ficam INTEIROS (C-15). Ao lado
nasce `v_eixo_vivos_sem_eco`, que classifica cada `produced` comparando quem
disse o lema primeiro em `session_turns` — mesmo molde do eixo paralelo do F6.1
(`migrations/0041`).

- Módulo: `tutor/evaluator/vazamento.py`; tabela derivada `producao_eco`,
  refeita no fim de `avaliar()` (`vazamento.recalcular`). Quatro estados:
  `espontaneo` · `eco` (conversa) · `eco_no_drill` (sancionado, regra 0a — o
  drill pode usar qualquer item) · `desconhecida` (sessão sem `text_live` do
  lado dela).
- Detector FROUXO de propósito (prefixo de lema), a heurística é a mesma do
  `scripts/vazamento_de_alvo.py` e mora em um lugar só. A auditoria à mão
  continua sendo quem refina.
- **Mais estável que `vivos_ancorados`**: depende de `session_turns` /
  `session_blocks`, que reavaliar não toca — NÃO entra em `congelados.py`.
- **Medido na coorte 2026-08-04**: dos 63 `vivos` — **33 espontâneos, 19 eco
  de conversa, 11 eco no drill**, 0 desconhecidos. Os 19 batem exatamente com
  a auditoria à mão (`scripts/vazamento_score.py`), o que valida o detector.
- Sai na primeira dobra do `tutor dashboard`, ao lado das leituras de
  ancoragem; registrado em `metric_axes` como `vivos_sem_eco`.

**Leitura:** `vivos` como «palavras que ele recuperou sozinho» vale para **33
de 63** lemas. 19 são eco de uma fala anterior da tutora na conversa.

## Saída 1 — tirar a forma de superfície do conjunto A do prompt (ABERTA)

Fica para quando o eixo `vivos_sem_eco` acumular sessões suficientes para
mostrar se o vazamento continua grande o bastante para valer o risco de
elicitação — e aí com número, não com hipótese. É bump de `formato_versao`.
