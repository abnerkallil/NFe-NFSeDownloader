"""Resolve o nome do município a partir do código IBGE (7 dígitos), para os campos
"Município / Sigla UF" do DANFSe (NT 008, item 2.4.5/Nota do campo: "Leiaute prevê a
informação do código do município com 7 dígitos da Tabela do IBGE. Utilizar a
descrição destes códigos. Concatenar o nome do município com a respectiva UF.").

Fonte: tabela oficial ANEXO_A-MUNICIPIO_IBGE-PAISES_ISO2-v1.00-SNNFSe-20251210.xlsx
(fornecida pelo Abner, baixada do portal nfse.gov.br), copiada sem alteração para
docs/tabelas/ neste projeto. Carregada uma vez por processo e mantida em memória
(cache simples) — ~5.570 municípios, arquivo pequeno (~210 KB).
"""
from __future__ import annotations

from pathlib import Path

_ARQUIVO = "ANEXO_A-MUNICIPIO_IBGE-PAISES_ISO2-v1.00-SNNFSe-20251210.xlsx"
_ABA = "TAB.MUN_IBGE"

# A coluna "Sigla UF" da planilha oficial vem vazia para a maioria dos estados
# (confirmado linha a linha: só os 7 primeiros estados, RO a TO, têm a sigla
# preenchida; de Maranhão em diante vem None) — não é problema de célula
# mesclada (ws.merged_cells.ranges está vazio), é um dado ausente no próprio
# arquivo. Como fallback, usa-se os 2 primeiros dígitos do código IBGE, que
# identificam a UF por um padrão oficial e fixo do IBGE (27 unidades
# federativas, sem ambiguidade).
_UF_POR_PREFIXO_IBGE = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}

_cache: dict | None = None


def _caminho_tabela() -> Path:
    return Path(__file__).resolve().parent.parent / "docs" / "tabelas" / _ARQUIVO


def _carregar() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    tabela = {}
    caminho = _caminho_tabela()
    if caminho.is_file():
        import openpyxl
        wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
        ws = wb[_ABA]
        linhas = ws.iter_rows(min_row=2, values_only=True)  # linha 1 = cabeçalho
        for _nome_uf, sigla_uf, nome_mun, codigo in linhas:
            if codigo:
                codigo = str(codigo).strip()
                sigla_uf = sigla_uf or _UF_POR_PREFIXO_IBGE.get(codigo[:2], "")
                tabela[codigo] = (nome_mun or "", sigla_uf)
        wb.close()
    _cache = tabela
    return tabela


def nome_municipio_uf(codigo_ibge: str) -> str:
    """'Nome do Município / UF' a partir do código IBGE de 7 dígitos, ou "" se o
    código não existir na tabela (ou a tabela não estiver disponível)."""
    codigo = (codigo_ibge or "").strip()
    if not codigo:
        return ""
    tabela = _carregar()
    nome, uf = tabela.get(codigo, ("", ""))
    if not nome:
        return ""
    return f"{nome} / {uf}" if uf else nome
