# Baselines de regressão

Medições congeladas, versionadas, para comparar contra quando trocar de engine.
Um arquivo por rodada, nomeado pela data em que foi **pontuada**. Nada aqui é
sobrescrito: uma engine nova gera um arquivo novo, e a comparação é entre os dois.

O áudio e as transcrições brutas ficam sob `data/` (gitignored — dado pessoal).
Aqui vai só o resumo, e ele tem que bastar para reproduzir a comparação.

| Arquivo | O que mede |
|---|---|
| `asr_error_preservation/2026-08-04.json` | Taxa de preservação de erro, 5 condições de ASR (SPEC §10) |
| `asr_hallucination/sessao00006.yaml` | Rótulo humano de alucinação por segmento, sessão 6 (V-3) |
| `error_events/2026-08-08_pre_reavaliacao.json` | As 29 `error_events` e as 16 linhas da fila **antes** da reavaliação retroativa do F5.8 |

### Por que o snapshot de `error_events` existe

`_limpar_derivados` apaga `error_events` por sessão e reinsere com ids novos —
reavaliar **substitui**, e isso está certo. Mas `anki_write_queue` guarda
`origin_id` **sem foreign key**: depois da reavaliação, 8 rejeições, 2
aprovações e a proveniência da única note escrita (`1786031083313`, origin 46)
apontariam para linhas que já não existem, sem erro nenhum. O arquivo é o que
torna recuperável *qual erro* cada decisão recusou. Ele cai na mesma exceção
declarada abaixo: contém alemão falado pelo Bruno.

### A exceção do `asr_hallucination/`, declarada

Esse arquivo **contém transcrição de fala real do Bruno**, o que contraria a
regra do parágrafo acima. A exceção é deliberada e o motivo é que não há
alternativa: o rótulo é *"este texto corresponde ao que se ouve?"*, e um rótulo
guardado sem o texto que ele julga não é auditável nem reprodutível — viraria uma
coluna de `alucinacao`/`fala_real` sem referente, exatamente o tipo de número que
o resto deste diretório existe para impedir.

Limites que tornam a exceção aceitável, e que valem a pena reler antes de mudar
qualquer coisa aqui:

- o repositório **não tem remote** (`git remote -v` vazio); nada disto sai da
  máquina hoje;
- **o áudio continua fora.** O YAML referencia `data/sessions/…/segments/`, que
  é gitignored. Quem clonar o repo tem os rótulos e os textos, não a voz;
- é **uma** sessão, 37 segmentos, 12 minutos, e não um caminho geral para
  versionar transcrição.

Se um remote for adicionado algum dia, esta decisão volta à mesa. Ela está aqui
escrita para que volte — e não para que seja descoberta depois.

## Como comparar uma engine nova

```powershell
# 1. transcreva o MESMO áudio, mesmo fixture
.venv\Scripts\python scripts\run_transcription.py --configs <nova> --variants 16k
# 2. pontue
.venv\Scripts\python scripts\score_regression.py --adjudicate
# 3. compare results.<cfg>.by_group[*].rate contra o baseline
```

Regressão = queda de `rate` em **qualquer** grupo. A média geral esconde: o
grupo `A_morphologie` é o que decide a arquitetura, e é o único que já chegou
perto do limiar de 70% do §10.

## Invariantes de um baseline

- **Modelo exato, não alias.** `gemini-flash-latest` não é reproduzível. O campo
  `conditions.*.models_observed` grava o que de fato respondeu, por unidade —
  inclusive quando o fallback entrou no meio da rodada.
- **`caveats` não é decoração.** Todo confound conhecido entra ali. Um baseline
  sem ressalvas é um baseline em que ninguém olhou.
- **`AMBIGUOUS` conta como não-preservado.** Nunca reclassifique para melhorar um
  número.
