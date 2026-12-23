# Roteiro — testar o Ambiente 2 em produção restrita (empresa piloto)

Este teste **não emite uma nota real**. Ele só confirma se o endereço novo do governo
(`/v2/nfse`) existe e responde, usando o ambiente de testes do próprio governo (produção
restrita) — nunca a produção de verdade. Nada fica gravado no histórico do app.

## Antes de começar

1. Abra o **NF Downloader** normalmente.
2. Clique em **"Configurar para Emissão de Notas"** na empresa piloto.
3. Na aba **Empresa**, procure o campo **"Ambiente de transmissão da NFS-e"** e confira se está
   marcado **"Ambiente 2 — novo endpoint /v2/, leiaute 1.02 (piloto, endpoint não confirmado)"**.
   - Se não estiver, troque para essa opção e clique em **"Salvar configuração"**.
   - **Importante:** deixe todas as outras empresas como estão (Ambiente 1) — só mude a empresa
     piloto.
4. Fique com a senha do certificado da empresa piloto em mãos (a mesma que você usa pra emitir
   notas dela hoje).

## Rodando o teste

1. Abra o **Prompt de Comando** (ou PowerShell) do Windows.
2. Entre na pasta do programa (a mesma pasta onde está o arquivo `adge_nf_downloader.pyw`):

   ```
   cd "D:\Projetos\Adge Download Nota Fiscal"
   ```

3. Rode o comando abaixo e aperte Enter:

   ```
   python scripts\testar_ambiente2_producao_restrita.py
   ```

4. O programa vai perguntar o **nome da empresa** — digite o nome exato da empresa piloto.
5. O programa vai pedir a **senha do certificado**. Digite-a e aperte Enter — a senha não aparece
   na tela enquanto você digita (isso é normal, é só pra ninguém ver por cima do seu ombro). A
   senha **não é gravada em nenhum lugar**.
6. Espere. Pode demorar até 1 minuto e meio. O programa vai mostrar o resultado na tela:
   - **"SUCESSO"** — o servidor novo aceitou o teste. Ótima notícia, me avise.
   - **"NÃO teve sucesso"** — vai aparecer uma mensagem de erro do servidor. Isso é esperado e é
     justamente o que estamos tentando descobrir (se o endereço existe ou não) — não é um
     problema seu nem da empresa piloto.

## Depois do teste

1. No final, o programa mostra o caminho de um arquivo, algo como:

   ```
   scripts\logs-teste-ambiente2\teste-ambiente2-20261222-080000.jsonl
   ```

2. **Me envie esse arquivo** (pela pasta do projeto, por e-mail ou como preferir). Ele tem os
   detalhes técnicos da resposta do governo (sem nenhuma senha ou dado do certificado) — é com
   isso que eu confirmo se o endereço novo (`/v2/nfse`) existe de verdade.
3. Se quiser rodar de novo (por exemplo, pra testar em outro dia), é só repetir os passos acima —
   cada execução gera um arquivo de log novo, com a hora no nome.

## Se algo der errado antes de chegar no resultado

- **"Não encontrei nenhuma empresa..."** — confira se digitou o nome certo da empresa piloto.
- **"...não está configurada no Ambiente 2..."** — volta no passo 3 de "Antes de começar" e marca
  o Ambiente 2 pra ela.
- **"Esta empresa não tem um certificado A1 (.pfx) cadastrado"** ou **"Certificado recusado"** —
  me avise com a mensagem completa que apareceu na tela.
- Qualquer outra mensagem de erro **antes** de "Enviando para..." — copie a mensagem inteira e me
  mande, sem tentar resolver sozinho.

## O que este teste NÃO faz

- Não emite nenhuma nota real.
- Não aparece no histórico de notas emitidas do app.
- Não pode ser cancelado, porque não é uma nota de verdade.
- Não afeta nenhuma outra empresa — só a que você escolher no passo 4.
