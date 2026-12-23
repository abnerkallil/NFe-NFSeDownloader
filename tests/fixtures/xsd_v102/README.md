# XSD oficial da DPS/NFS-e Nacional (v1.02, Ambiente 2 de produção)

Arquivos baixados sem alteração de
`https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual/esquemas-xsd-v1.02-20261208.zip`
(publicado 08/12/2026, baixado em 21/12/2026 — leiaute do Ambiente 2, que roda em paralelo ao
Ambiente 1/v1.01 sem data de desligamento publicada; ver `PLANO-ATUALIZACAO-FISCAL.md`).

URL do link do site aponta para a página HTML (SPA React); o binário real do zip está em
`<URL-da-página>/@@download/file` (padrão de download de arquivo do Plone 6, CMS do portal
gov.br/nfse) — sem esse sufixo, o `GET` devolve a página HTML, não o zip.

Contém: `DPS_v1.02.xsd`, `NFSe_v1.02.xsd`, `evento_v1.02.xsd`, `pedRegEvento_v1.02.xsd`,
`tiposCnc_v1.02.xsd`, `tiposComplexos_v1.02.xsd`, `tiposEventos_v1.02.xsd`,
`tiposSimples_v1.02.xsd`, `CNC_v1.00.xsd`, `xmldsig-core-schema.xsd` — os mesmos 10 arquivos
listados no zip oficial, confirmados por `unzip -l`.

Esta etapa (0.2 do Plano Mestre de Atualização Fiscal) só vendoriza os arquivos para uso futuro
nas Fases 1+ (schema dual). Nenhum teste existente referencia esta pasta ainda; o XSD ativo em
todo o código continua sendo o v1.01 em `tests/fixtures/xsd/`, que não foi tocado.

## Verificação feita nesta etapa

- Todos os 10 arquivos são XML bem formado (`xml.etree.ElementTree.parse` sem erro em cada um).
- Checagem cruzada do achado G8 do plano (bug do padrão `TSSerieDPS`): em `tiposSimples_v1.02.xsd`,
  o padrão é `[0-9]{1,4}|[0-8][0-9]{4}`, sem os caracteres literais `^`/`$` que quebram o XSD v1.01
  (ver `tests/fixtures/xsd/README.md`) — confirma que o bug foi corrigido nesta versão.
