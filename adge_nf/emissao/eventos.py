"""Cancelamento de NFS-e (evento `e101101`). Leiaute confirmado contra o XSD oficial de produção
RESTRITA/homologação (`tests/fixtures/xsd_ibscbs/pedRegEvento_v1.01.xsd` + `tiposEventos_v1.01.xsd`
— ver README em `tests/fixtures/xsd_ibscbs/`) e a API confirmada no manual oficial ("Manual dos
Contribuintes - Sistema Nacional NFS-e", seção 1.5 "API Eventos", `documentacao-atual`, gov.br/nfse):
só o cliente monta e assina o `<pedRegEvento>` (`TCPedRegEvt`: `infPedReg` + `Signature` opcional no
XSD, mas sempre assinado aqui, como a DPS); o `<TCEvento>` completo (com `ambGer`/`nSeqEvento`/
`dhProc`) é gerado pelo SISTEMA depois de aceitar o pedido — não é algo que o emitente constrói.

NÃO confirmado contra o manual oficial (ele não dá o schema exato do envelope JSON) — convergência
de fontes de mercado (mesma base de `transmissao.py`): corpo JSON
`{"pedidoRegistroEventoXmlGZipB64": "<base64 do gzip do XML assinado>"}`, no mesmo recurso
`POST /nfse/{chaveAcesso}/eventos` confirmado pelo manual oficial. **Ajustar no primeiro teste em
homologação, junto com `transmissao.enviar`.**

A construção do atributo `Id` de `infPedReg` (`TSIdPedRegEvt`) depende do `versao_leiaute`:

- Modo `"1.01"` (produção real em uso, NÃO mexer — decisão do Abner em 21/12/2026): regex
  `PRE[0-9]{8}(1[0-9]{14}|2[0-9A-Z]{14})[0-9]{33}` — best-effort a partir da chave de acesso, pois a
  anotação do próprio XSD ("chave de acesso completa + tipo + sequencial") não bate em tamanho com o
  regex dele mesmo (50+6+3=59 caracteres depois de "PRE", mas o regex só aceita 56); construído aqui
  batendo com o regex (que é o que o validador de verdade confere), não com a prosa.
- Modo `"1.02"` (Etapa 6.1, Consultoria Fiscal, confirmado campo a campo contra
  `tests/fixtures/xsd_v102/tiposSimples_v1.02.xsd`): regex
  `PRE[0-9]{9}[0-9A-Z]{14}[0-9]{22}[0-9A-Z]{4}[0-9][0-9]{6}` — `"PRE"` + chave de acesso completa, sem
  nenhuma modificação (50 posições, já no formato alfanumérico de G14) + código do evento (6 dígitos,
  `"101101"` para cancelamento) — sem o número sequencial do pedido (`nPedRegEvento`), apesar do que
  diz a documentação do tipo; erro oficial se divergir: E1827."""
from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET

from ..core import ErroAdge

NS_EVT = "http://www.sped.fazenda.gov.br/nfse"
VERSAO_LEIAUTE = "1.01"
CODIGO_EVENTO_CANCELAMENTO = "101101"

MOTIVOS_CANCELAMENTO = {
    "1": "Erro na Emissão",
    "2": "Serviço não Prestado",
    "9": "Outros",
}
"""`e101101/cMotivo` (`TSCodJustCanc`)."""


def _doc_cnpj_cpf(s) -> str:
    """CPF/CNPJ sem pontuação. CNPJ alfanumérico (Receita Federal, G16) pode ter letras nas 12
    primeiras posições — diferente de uma remoção só-dígitos, que apagaria essas letras; CPF
    continua só dígitos (regra inalterada), então o resultado é o mesmo dos dois jeitos. Mesma
    lógica de `dps._doc_cnpj_cpf`, replicada aqui (G16 vale para qualquer `versao_leiaute`, não é
    regra do Ambiente Nacional)."""
    return re.sub(r"[^0-9A-Za-z]", "", str(s or "")).upper()


def _sub(pai, tag, texto=None, **attrs):
    el = ET.SubElement(pai, tag, attrs)
    if texto is not None:
        el.text = str(texto)
    return el


def _id_pedregevt(chave_acesso: str, tipo_evento: str, n_pedregevento: int) -> str:
    """Modo `"1.01"` — produção real em uso, NÃO alterar (decisão do Abner, 21/12/2026)."""
    chave = (chave_acesso or "").ljust(50, "0")[:50]
    indicador = chave[8] if len(chave) > 8 and chave[8] in "12" else "1"
    miolo14 = (chave[9:23] or "").ljust(14, "0")[:14]
    resto33 = (str(tipo_evento) + str(n_pedregevento).zfill(3)).zfill(33)[-33:]
    return f"PRE{chave[:8]}{indicador}{miolo14}{resto33}"


def _id_pedregevt_v102(chave_acesso: str, codigo_evento: str) -> str:
    """Modo `"1.02"` (Etapa 6.1/6.2) — `"PRE"` + chave de acesso completa (50 posições, sem
    modificação) + código do evento (6 dígitos). Sem `nPedRegEvento` no Id, confirmado contra
    `TSIdPedRegEvt` em `tiposSimples_v1.02.xsd`."""
    chave = (chave_acesso or "").ljust(50, "0")[:50]
    return f"PRE{chave}{str(codigo_evento).zfill(6)}"


def montar_cancelamento_xml(chave_acesso: str, documento_autor: str, motivo_codigo: str, motivo_texto: str, *,
                             tp_amb: str = "2", n_pedregevento: int = 1,
                             dh_evento: dt.datetime | None = None, versao_app: str = "",
                             versao_leiaute: str = VERSAO_LEIAUTE) -> str:
    """Monta o `<pedRegEvento>` (evento `e101101`, cancelamento), sem assinatura — assinar com
    `assinatura.assinar_pedido_evento` antes de enviar. `documento_autor`: CPF/CNPJ de quem está
    cancelando (normalmente o prestador que emitiu a nota) — CNPJ alfanumérico (G16) é preservado.
    `motivo_codigo`: ver `MOTIVOS_CANCELAMENTO`; `motivo_texto`: mínimo 15 caracteres (regra do
    leiaute, `TSMotivo`). `versao_leiaute`: `"1.01"` (default, produção real, Id como hoje) ou
    `"1.02"` (Id = `"PRE"` + chave + código do evento, ver Etapa 6.1/6.2)."""
    if motivo_codigo not in MOTIVOS_CANCELAMENTO:
        raise ErroAdge(f"Código de motivo de cancelamento inválido: {motivo_codigo!r} (use {list(MOTIVOS_CANCELAMENTO)}).")
    if len(motivo_texto.strip()) < 15:
        raise ErroAdge("Motivo do cancelamento precisa ter pelo menos 15 caracteres (regra do leiaute oficial).")
    doc = _doc_cnpj_cpf(documento_autor)
    if len(doc) not in (11, 14):
        raise ErroAdge("Documento do autor do cancelamento precisa ser um CPF ou CNPJ válido.")
    dh_evento = dh_evento or dt.datetime.now().astimezone()

    if versao_leiaute == "1.02":
        id_pedregevt = _id_pedregevt_v102(chave_acesso, CODIGO_EVENTO_CANCELAMENTO)
    else:
        id_pedregevt = _id_pedregevt(chave_acesso, CODIGO_EVENTO_CANCELAMENTO, n_pedregevento)

    root = ET.Element("pedRegEvento", {"xmlns": NS_EVT, "versao": versao_leiaute})
    inf = ET.SubElement(root, "infPedReg", {"Id": id_pedregevt})
    _sub(inf, "tpAmb", tp_amb)
    _sub(inf, "verAplic", (versao_app or "adge-nf-downloader")[:20])
    _sub(inf, "dhEvento", dh_evento.strftime("%Y-%m-%dT%H:%M:%S") + dh_evento.strftime("%z")[:3] + ":" + dh_evento.strftime("%z")[3:])
    if len(doc) == 11:
        _sub(inf, "CPFAutor", doc)
    else:
        _sub(inf, "CNPJAutor", doc)
    _sub(inf, "chNFSe", chave_acesso)
    e101101 = _sub(inf, "e101101")
    _sub(e101101, "xDesc", "Cancelamento de NFS-e")
    _sub(e101101, "cMotivo", motivo_codigo)
    _sub(e101101, "xMotivo", motivo_texto.strip()[:255])

    # Mesma correção do E1229 aplicada em dps.py: declaração UTF-8 explícita.
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True).decode("utf-8")
