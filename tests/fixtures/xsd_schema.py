"""Carrega o XSD oficial da DPS (`tests/fixtures/xsd/`, ver README.md ali) para validar de verdade
o XML que `dps.montar_xml` gera. Neutraliza em memória o bug conhecido do `TSSerieDPS` (padrão com
`^`/`$` literais, que torna o padrão insatisfazível por qualquer série real — ver README.md);
nunca grava essa correção em disco."""
from __future__ import annotations

import functools
from pathlib import Path

from lxml import etree

XSD_DIR = Path(__file__).parent / "xsd"
XSD_DIR_IBSCBS = Path(__file__).parent / "xsd_ibscbs"
XSD_DIR_V102 = Path(__file__).parent / "xsd_v102"
_PADRAO_SERIE_QUEBRADO = r"^0{0,4}\d{1,5}$"
_PADRAO_SERIE_CORRIGIDO = r"0{0,4}\d{1,5}"


@functools.lru_cache(maxsize=2)
def esquema_dps(versao: str = "1.01") -> etree.XMLSchema:
    """`versao="1.01"` (default, Ambiente 1 em produção real hoje): XSD de produção vigente, com o
    patch em memória do bug do `TSSerieDPS` (ver README.md em `tests/fixtures/xsd/`). `versao="1.02"`
    (Ambiente 2, Etapa 1.2 do PLANO-ATUALIZACAO-FISCAL.md): XSD oficial em `tests/fixtures/xsd_v102/`,
    sem patch — o bug não existe lá (G8)."""
    if versao == "1.02":
        return etree.XMLSchema(etree.parse(str(XSD_DIR_V102 / "DPS_v1.02.xsd")))
    if versao != "1.01":
        raise ValueError(f'versao de leiaute desconhecida: "{versao}" (esperado "1.01" ou "1.02")')

    tipos_simples = etree.parse(XSD_DIR / "tiposSimples_v1.01.xsd")
    for el in tipos_simples.iter("{http://www.w3.org/2001/XMLSchema}pattern"):
        if el.get("value") == _PADRAO_SERIE_QUEBRADO:
            el.set("value", _PADRAO_SERIE_CORRIGIDO)

    # XMLSchema precisa resolver os `xs:include` a partir de um parser que já tenha a árvore
    # corrigida em memória para tiposSimples; o jeito mais simples e robusto é registrar essa
    # árvore num resolvedor customizado pelo caminho original do arquivo.
    class _Resolvedor(etree.Resolver):
        def resolve(self, url, pubid, context):
            if url.endswith("tiposSimples_v1.01.xsd"):
                return self.resolve_string(etree.tostring(tipos_simples), context)
            return None

    parser = etree.XMLParser()
    parser.resolvers.add(_Resolvedor())
    dps_doc = etree.parse(str(XSD_DIR / "DPS_v1.01.xsd"), parser=parser)
    return etree.XMLSchema(dps_doc)


@functools.lru_cache(maxsize=1)
def esquema_dps_ibscbs() -> etree.XMLSchema:
    """XSD de produção RESTRITA/homologação (`tests/fixtures/xsd_ibscbs/`, ver README ali) — só
    esse pacote tem o grupo `IBSCBS`. Esse pacote já corrige sozinho o bug do `TSSerieDPS` (ver
    README), então não precisa do patch em memória que `esquema_dps()` aplica."""
    return etree.XMLSchema(etree.parse(str(XSD_DIR_IBSCBS / "DPS_v1.01.xsd")))
