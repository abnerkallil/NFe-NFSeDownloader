# Grade oficial do DANFSe (molde vendorizado da "Prova de Faca")

`grade_oficial_danfse_v1.json` — vendorizado sem alteração manual a partir da medição por
extração vetorial (`pdfplumber`) de um PDF oficial real do portal nacional da NFS-e (dados
anonimizados), em 23/12/2026.

Guarda só as medidas que são realmente fixas em qualquer nota (larguras de coluna, altura de
linha, respiro mínimo entre blocos, regras de destaque relativas a cada bloco) — nunca
posições Y absolutas, porque a altura de um bloco varia com o texto da nota (NT 008, Nota:
"utilizar reticências" quando não couber) e "funcionar para qualquer nota" é a exigência do
Abner (23/12/2026, "Prova de Faca").

A medição completa da nota 98 (com posições Y absolutas, usada só para CONFIRMAR os números
fixos acima, nunca como verdade universal) está em
`/mnt/project-files/adge-nf-downloader-v2/danfse-png/grade_oficial_medicoes.json` — fora do
repositório do app porque é material de trabalho da thread, não dado vendorizado do produto.

Usado por `adge_nf/danfse_prova_de_faca.py` (conferência vetorial) a cada geração de PDF, via
`gerar_pdf_danfse()` — ver `/mnt/project-files/plano_prova_de_faca.md`.

**Nunca editar este JSON à mão para fazer um teste passar.** Só substituir por uma nova
medição oficial, aprovada pelo Abner, documentando aqui a nova fonte/data/arquivo.
