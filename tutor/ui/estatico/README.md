# `tutor/ui/estatico/` — a fonte da GUI

- `inter-latin-wght-normal.woff2` — Inter variável (pesos 100–900), subset
  latino, do pacote `@fontsource-variable/inter@5.1.0`. Baixada em 2026-10-25.
- `OFL.txt` — a licença (SIL Open Font License 1.1). Fica ao lado do arquivo.

`tutor/ui/estilo.py::_fonte_embutida()` lê o `.woff2` e o embute na folha como
`data:` URI. **Não há rota de estático**: o `reports/dashboard.html` precisa
continuar sendo um arquivo só que abre offline, e o teste de zero rede proíbe
`<link>`, `<script src` e `http`. Se o arquivo sumir, a folha cai para a pilha
do sistema sem erro.
