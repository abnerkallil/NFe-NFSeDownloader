"""Geracao de DANFE (NF-e modelo 55) a partir do XML ja baixado/autorizado.

Fontes oficiais usadas (ver PLANEJAMENTO-DANFE-NFe.md para citacoes completas):
- MOC Visao Geral v7.0, sec 2.2.6 (chave de acesso / digito verificador modulo 11).
- Anexo II v7.00/out-2020 (layout, dimensoes, codigo de barras CODE-128C modulo 103).
- Anexo I rev 7.03/out-2020 (tags/grupos C, E, I, N, O, U/UA, W, X, Y/YA, Z).
- NT 2026.010 v1.00 (out/2026, producao desde 01/12/2026) - apresentacao no
  DANFE dos novos totais e campos de IBS/CBS/IS.
- NT 2025.002-RTC v1.00 (mar/2025, producao desde 01/10/2025) - leiaute/XSD
  oficial que confirma os XPaths usados abaixo para o Grupo UB (por item) e
  o bloco de totais IBSCBSSelTot. Confirmacao por PROSA das regras de
  validacao (secao 7, regras UB13-20 e UB13-30, que citam literalmente
  "imposto/IBSCBS/gIBSCBS" e "imposto/IBSCBS/gIBSCBSMono") - usada de
  preferencia a tabela de campos da secao 6, porque essa tabela tem ao menos
  uma coluna "Pai" inconsistente com a propria prosa do documento (UB01/UB12
  aparecem na tabela com pai "H01", mas a prosa das regras de validacao os
  trata como dentro de "imposto"/M01).
- NT 2025.002-RTC v1.60 (dez/2026, baixada em Downloads como
  NT_2025.002_v1.60_RTC_NF-e_IBS_CBS_IS_261127.pdf) - PDF lido por inteiro
  (tabela estrutural do Grupo W03, p.36-37, e regras de validacao, p.89-90).
  Confirma que o grupo unico IBSCBSSelTot(W31, v1.00) foi dividido em dois
  grupos IRMAOS, ambos filhos diretos de W01 (elemento <total>):
  ISTot(W31, so vIS/W33) e IBSCBSTot(W34, o resto do bloco). Confirma tambem
  que vTotNF(W60) foi renomeado para vNFTot, tambem filho direto de W01
  (nao mais dentro de gMono). E cria, dentro de IBSCBSTot/gMono(W57), os
  totais vIBSMonoReten(W59a)/vCBSMonoReten(W59b)/vIBSMonoRet(W59c)/
  vCBSMonoRet(W59d); e, como FILHO DIRETO de IBSCBSTot (irmao de gMono, nao
  dentro dele), o grupo gEstornoCred(W59e) -> vIBSEstCred(W59f)/
  vCBSEstCred(W59g). Implementacao desses totais (vNFTot) so e obrigatoria
  em producao a partir de 26/04/2027 (regra W60-05/10), mas o leiaute ja
  pode aparecer antes.
- Anexo II v7.00/out-2020 (releitura, 23/12/2026, pedido do Abner apos
  estilizacao visual equivalente no DANFSe): o texto do Anexo II NAO usa a
  palavra "borda" nenhuma vez (busca integral no PDF) - a diagramacao exata
  dos quadros (posicao/tamanho/se cada quadro tem os 4 lados fechados) fica
  nos templates visuais do Anexo III.02-III.05 (citados na secao 3.6.3, pag.
  15), que esta thread NAO tem em maos (fora do escopo dos PDFs ja lidos).
  Por isso a moldura unica + linha separadora por bloco (ver
  `gerar_pdf_danfe`) foi aplicada como estilo seguro: nao contradiz nada no
  texto do Anexo II, e este modulo ja e documentado (comentario abaixo,
  secao "Geracao do PDF") como layout simplificado, sem pretensao de
  replicar o leiaute oficial pixel-a-pixel. Nao ha, no texto lido, previsao
  de um bloco de rodape novo alem do que ja existe (campo "Informacoes
  Complementares" e quadro "Reservado ao Fisco", secao 3.3.3, pag. 14) - por
  isso nenhum bloco de rodape novo foi criado.

NAO implementado (por falta de confirmacao em fonte oficial):
- Grupo "IS"/"gIS"/"seletivo" (Imposto Seletivo por item, UB01-UB11): a
  propria NT 2025.002 usa 3 nomes diferentes para o mesmo grupo em pontos
  distintos do texto (tabela: "IS"; regra UB01-10: "grupo: gIS"; regra
  UB11-10: "tag: imposto/seletivo") - sem um nome de elemento XML
  consistente, NAO extraimos este grupo (diferente do grupo IBSCBS, cujo
  nome e consistente em toda a NT).
- Regra de "preco comercial" da NT 2026.010 v1.10 (colunas VLR UNIT/VLR TOTAL
  mostrando o preco ja com IBS/CBS/IS, sem formula fechada publicada): v1.10
  so foi lida via mirror de terceiro, sem confirmacao contra a fonte oficial
  (nfe.fazenda.gov.br). Fica isolada atras de MOSTRAR_PRECO_COMERCIAL = False
  ate essa confirmacao ou decisao expressa do Abner.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from adge_nf.pdf_comum import desenhar_destaque, desenhar_linha, desenhar_moldura

NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}

# Camada B (NT 2026.010 v1.10, preco comercial) - fonte so verificada por mirror,
# nao pela fonte oficial. Logica ainda nao escrita; quando escrita, deve checar
# esta flag antes de ativar.
MOSTRAR_PRECO_COMERCIAL = False


class ErroDanfe(Exception):
    pass


# --------------------------------------------------------------------------
# Chave de acesso - MOC Visao Geral, sec 2.2.6.2 (digito verificador modulo 11)
# --------------------------------------------------------------------------

def digito_verificador_chave(chave_43: str) -> int:
    """Calcula o DV (44o digito) dos 43 digitos da chave de acesso.

    Pesos de 2 a 9, aplicados da direita para a esquerda, ciclicamente.
    soma = sum(digito * peso); DV = 11 - (soma % 11); DV = 0 se resto for 0 ou 1.
    (MOC Visao Geral v7.0, sec 2.2.6.2, exemplo numerico conferido manualmente.)
    """
    if len(chave_43) != 43 or not chave_43.isdigit():
        raise ErroDanfe("chave de 43 digitos invalida para calculo do DV")
    soma = 0
    peso = 2
    for digito in reversed(chave_43):
        soma += int(digito) * peso
        peso = peso + 1 if peso < 9 else 2
    resto = soma % 11
    return 0 if resto in (0, 1) else 11 - resto


def validar_chave_acesso(chave44: str) -> bool:
    chave44 = (chave44 or "").strip()
    if len(chave44) != 44 or not chave44.isdigit():
        return False
    return digito_verificador_chave(chave44[:43]) == int(chave44[43])


# --------------------------------------------------------------------------
# Codigo de barras CODE-128C - Anexo II, secao 2 (p.6-7), especificacao do
# codigo de barras. Verificado contra o exemplo numerico do proprio Anexo II
# (chave ficticia "09758364" -> DV=48) e contra o codigo-fonte do reportlab
# (modulo 103).
#
# Largura minima do modulo da barra (Anexo II, secao 2, p.7): com 44
# caracteres / 22 simbolos, o calculo do proprio manual da
# 242 (simbolos*modulos) + 20 (margem) + 11 (Start C) + 11 (DV) + 13 (Stop)
# = 297 posicoes-modulo; largura total minima 6 cm => 6 cm / 297 = 0,02 cm
# por modulo (0,2 mm). Usamos esse minimo oficial, sem valor arbitrario.
# --------------------------------------------------------------------------

LARGURA_MODULO_BARRA_MM = 0.2  # Anexo II, secao 2, p.7 (0,02 cm, calculo acima)


def desenhar_codigo_barras_chave(chave44: str, altura_mm: float = 13.0) -> Code128:
    """Retorna um objeto Code128 (Subset C) pronto para barra.drawOn(canvas, x, y)."""
    if not validar_chave_acesso(chave44):
        raise ErroDanfe("chave de acesso invalida para gerar codigo de barras")
    return Code128(chave44, barHeight=altura_mm * mm, barWidth=LARGURA_MODULO_BARRA_MM * mm)


# --------------------------------------------------------------------------
# Estruturas de dados (campos conforme Anexo I; grupos/ids citados nos comentarios)
# --------------------------------------------------------------------------

@dataclass
class Endereco:
    xLgr: str = ""
    nro: str = ""
    xCpl: str = ""
    xBairro: str = ""
    xMun: str = ""
    UF: str = ""
    CEP: str = ""
    fone: str = ""


@dataclass
class Emitente:
    doc: str = ""  # CNPJ (C02) ou CPF (C02a)
    xNome: str = ""  # C02/C03 -> usamos xNome (C03) como razao social
    IE: str = ""  # C17
    IM: str = ""  # C19 (quando prestador de servico)
    CRT: str = ""  # C21 - regime tributario (1 Simples, 2 Simples excesso, 3 Normal)
    endereco: Endereco = field(default_factory=Endereco)


@dataclass
class Destinatario:
    doc: str = ""  # E02 CNPJ ou E03 CPF
    xNome: str = ""  # E04
    IE: str = ""  # E17
    endereco: Endereco = field(default_factory=Endereco)


@dataclass
class ItemProduto:
    nItem: str = ""
    cProd: str = ""  # I02
    xProd: str = ""  # I04
    NCM: str = ""  # I05
    CFOP: str = ""  # I08
    uCom: str = ""  # I09
    qCom: str = ""  # I10
    vUnCom: str = ""  # I10a
    vProd: str = ""  # I11
    # ICMS (grupo N, campos comuns entre as variantes de CST/CSOSN)
    CST_ICMS: str = ""  # N12
    vBC_ICMS: str = ""  # N15
    pICMS: str = ""  # N16
    vICMS: str = ""  # N17
    # IPI (grupo O)
    CST_IPI: str = ""  # O09
    vIPI: str = ""  # O14
    # Grupo UB/IBSCBS (NT 2025.002-RTC v1.00, tabela secao 6 + regras de
    # validacao secao 7, caminho confirmado por texto explicito das regras
    # UB13-20/UB13-30: "imposto/IBSCBS/gIBSCBS", "imposto/IBSCBS/gIBSCBSMono"
    # -> <det><imposto><IBSCBS><gIBSCBS>...). So o grupo IBSCBS; o Imposto
    # Seletivo (grupo "IS"/"gIS"/"seletivo" - a propria NT usa os 3 nomes de
    # forma inconsistente) NAO esta implementado por falta de confirmacao de
    # qual e o nome real do elemento XML.
    IBSCBS_CST: str = ""  # UB13
    IBSCBS_cClassTrib: str = ""  # UB14
    IBSCBS_vBC: str = ""  # UB16 (gIBSCBS/vBC)
    IBSCBS_pIBSUF: str = ""  # UB18 (gIBSUF/pIBSUF) ou UB28 (gRed/pAliqEfet) se houver reducao
    IBSCBS_vIBSUF: str = ""  # UB35 (gIBSUF/vIBSUF)
    IBSCBS_pIBSMun: str = ""  # UB37 (gIBSMun/pIBSMun) ou UB47 (gRed/pAliqEfet) se houver reducao
    IBSCBS_vIBSMun: str = ""  # UB54 (gIBSMun/vIBSMun)
    IBSCBS_pCBS: str = ""  # UB61 (gCBS/pCBS)
    IBSCBS_vCBS: str = ""  # UB83 (gCBS/vCBS)


@dataclass
class Totais:
    vBC: str = ""  # W03
    vICMS: str = ""  # W04
    vBCST: str = ""  # W05
    vST: str = ""  # W06
    vProd: str = ""  # W07
    vFrete: str = ""  # W08
    vSeg: str = ""  # W09
    vDesc: str = ""  # W10
    vII: str = ""  # W11
    vIPI: str = ""  # W12
    vPIS: str = ""  # W13
    vCOFINS: str = ""  # W14
    vOutro: str = ""  # W15
    vNF: str = ""  # W16
    # Bloco novo "IBSCBSSelTot" (NT 2025.002-RTC v1.00, secao 6, tabela "Grupo
    # W03" - apesar do nome, e um grupo PROPRIO, nao campos soltos dentro de
    # ICMSTot. Caminho confirmado pela propria tabela da NT (coluna "Pai"):
    # IBSCBSSelTot(W31) -> gSel(W32) -> vBCIS(W33)/vIS(W34);
    # IBSCBSSelTot -> vBCIBSCBS(W35);
    # IBSCBSSelTot -> gIBS(W36) -> gIBSUFTot(W37) -> vDif(W38)/vDevTrib(W39)/vIBSUF(W41);
    # gIBS -> gIBSMunTot(W42) -> vDif(W43)/vDevTrib(W44)/vIBSMun(W46);
    # gIBS -> vIBSTot(W47)/vCredPres(W48)/vCredPresCondSus(W49);
    # IBSCBSSelTot -> gCBS(W50) -> vCredPres(W51)/vCredPresCondSus(W52)/vDif(W53)/vDevTrib(W54)/vCBS(W56);
    # IBSCBSSelTot -> gMono(W57) -> vTotIBSMono(W58)/vTotCBSMono(W59).
    # vTotNF (W60) a propria tabela da NT lista como filho de gMono(W57), o
    # que nao faz sentido semantico (total geral da NF dentro do grupo da
    # monofasia) - suspeito de erro de alinhamento de coluna na extracao do
    # PDF (o mesmo tipo de erro que a validacao por prosa corrigiu para o
    # grupo UB/IBSCBS, ver ItemProduto). Por isso buscamos vTotNF em
    # qualquer lugar dentro de IBSCBSSelTot, sem fixar o pai exato.
    vBCIS: str = ""  # W33
    vIS: str = ""  # W34
    vBCIBSCBS: str = ""  # W35
    vIBSUF: str = ""  # W41
    vIBSMun: str = ""  # W46
    vIBSTot: str = ""  # W47
    vCBS: str = ""  # W56
    vTotIBSMono: str = ""  # W58
    vTotCBSMono: str = ""  # W59
    vTotNF_ibscbs: str = ""  # W60 (posicao exata no XML nao confirmada, ver comentario acima)
    # NT 2025.002-RTC v1.60 (dez/2026): novos totais dentro de
    # IBSCBSTot/gMono(W57), confirmados por leitura integral do PDF oficial
    # (ver citacao no topo do modulo).
    vIBSMonoReten: str = ""  # W59a (IBSCBSTot/gMono)
    vCBSMonoReten: str = ""  # W59b (IBSCBSTot/gMono)
    vIBSMonoRet: str = ""  # W59c (IBSCBSTot/gMono)
    vCBSMonoRet: str = ""  # W59d (IBSCBSTot/gMono)
    # gEstornoCred(W59e) e filho direto de IBSCBSTot(W34), IRMAO de gMono
    # (nao filho dele) - conferido na tabela estrutural do Grupo W03.
    vIBSEstCred: str = ""  # W59f (IBSCBSTot/gEstornoCred)
    vCBSEstCred: str = ""  # W59g (IBSCBSTot/gEstornoCred)


@dataclass
class DadosDanfe:
    chave: str = ""
    numero: str = ""
    serie: str = ""
    natureza: str = ""
    tp_nf: str = ""  # 0 entrada, 1 saida
    dh_emi: str = ""
    dh_recbto: str = ""
    nProt: str = ""
    emitente: Emitente = field(default_factory=Emitente)
    destinatario: Destinatario = field(default_factory=Destinatario)
    itens: list[ItemProduto] = field(default_factory=list)
    totais: Totais = field(default_factory=Totais)
    inf_cpl: str = ""  # Z03
    inf_ad_fisco: str = ""  # Z02


# --------------------------------------------------------------------------
# Parser - le o XML ja autorizado (nfeProc) e monta DadosDanfe.
# Rotina nova e separada de adge_nf.nfe.parse_nfe(): nao reutiliza nem altera
# o parser existente, para nao arriscar quebrar o fluxo de download/planilha.
# --------------------------------------------------------------------------

def _t(el, tag, default=""):
    if el is None:
        return default
    f = el.find(f"nfe:{tag}", NS)
    return f.text.strip() if f is not None and f.text else default


def _endereco_de(el, prefixo_tag):
    end = el.find(f"nfe:{prefixo_tag}", NS)
    if end is None:
        return Endereco()
    return Endereco(
        xLgr=_t(end, "xLgr"),
        nro=_t(end, "nro"),
        xCpl=_t(end, "xCpl"),
        xBairro=_t(end, "xBairro"),
        xMun=_t(end, "xMun"),
        UF=_t(end, "UF"),
        CEP=_t(end, "CEP"),
        fone=_t(end, "fone"),
    )


def _emitente_de(inf_nfe):
    emit = inf_nfe.find("nfe:emit", NS)
    if emit is None:
        raise ErroDanfe("XML sem grupo emit (C01)")
    return Emitente(
        doc=_t(emit, "CNPJ") or _t(emit, "CPF"),
        xNome=_t(emit, "xNome"),
        IE=_t(emit, "IE"),
        IM=_t(emit, "IM"),
        CRT=_t(emit, "CRT"),
        endereco=_endereco_de(emit, "enderEmit"),
    )


def _destinatario_de(inf_nfe):
    dest = inf_nfe.find("nfe:dest", NS)
    if dest is None:
        return Destinatario()
    return Destinatario(
        doc=_t(dest, "CNPJ") or _t(dest, "CPF"),
        xNome=_t(dest, "xNome"),
        IE=_t(dest, "IE"),
        endereco=_endereco_de(dest, "enderDest"),
    )


def _icms_de(imposto_el):
    icms = imposto_el.find("nfe:ICMS", NS)
    if icms is None:
        return "", "", "", ""
    # grupo N tem variantes (ICMS00, ICMS10, ICMS20, ... ICMSSN...); os campos
    # comuns (CST/orig+CST, vBC, pICMS, vICMS) ficam no primeiro filho real.
    for variante in list(icms):
        cst = _t(variante, "CST") or _t(variante, "CSOSN")
        vbc = _t(variante, "vBC")
        picms = _t(variante, "pICMS")
        vicms = _t(variante, "vICMS")
        return cst, vbc, picms, vicms
    return "", "", "", ""


def _ipi_de(imposto_el):
    ipi = imposto_el.find("nfe:IPI", NS)
    if ipi is None:
        return "", ""
    for variante in list(ipi):
        if variante.tag.endswith("IPITrib") or variante.tag.endswith("IPINT"):
            cst = _t(variante, "CST")
            vipi = _t(variante, "vIPI")
            return cst, vipi
    return "", ""


def _ibscbs_de(det):
    """Grupo UB/IBSCBS por item (NT 2025.002-RTC v1.00). Caminho confirmado
    pela prosa das regras de validacao UB13-20/UB13-30: det/imposto/IBSCBS/
    gIBSCBS (e gIBSCBSMono). Prefere a aliquota efetiva (gRed/pAliqEfet)
    quando o grupo de reducao (gRed) estiver presente, senao usa a aliquota
    cheia (pIBSUF/pIBSMun/pCBS), conforme a propria NT orienta nas regras
    UB54-10 ("Observacao 2") e UB63-10.
    """
    imposto = det.find("nfe:imposto", NS)
    if imposto is None:
        return {}
    ibscbs = imposto.find("nfe:IBSCBS", NS)
    if ibscbs is None:
        return {}
    gibscbs = ibscbs.find("nfe:gIBSCBS", NS)
    if gibscbs is None:
        return {"IBSCBS_CST": _t(ibscbs, "CST"), "IBSCBS_cClassTrib": _t(ibscbs, "cClassTrib")}

    gibsuf = gibscbs.find("nfe:gIBSUF", NS)
    p_ibsuf, v_ibsuf = "", ""
    if gibsuf is not None:
        gred = gibsuf.find("nfe:gRed", NS)
        p_ibsuf = _t(gred, "pAliqEfet") if gred is not None else _t(gibsuf, "pIBSUF")
        v_ibsuf = _t(gibsuf, "vIBSUF")

    gibsmun = gibscbs.find("nfe:gIBSMun", NS)
    p_ibsmun, v_ibsmun = "", ""
    if gibsmun is not None:
        gred = gibsmun.find("nfe:gRed", NS)
        p_ibsmun = _t(gred, "pAliqEfet") if gred is not None else _t(gibsmun, "pIBSMun")
        v_ibsmun = _t(gibsmun, "vIBSMun")

    gcbs = gibscbs.find("nfe:gCBS", NS)
    p_cbs, v_cbs = "", ""
    if gcbs is not None:
        gred = gcbs.find("nfe:gRed", NS)
        p_cbs = _t(gred, "pAliqEfet") if gred is not None else _t(gcbs, "pCBS")
        v_cbs = _t(gcbs, "vCBS")

    return {
        "IBSCBS_CST": _t(ibscbs, "CST"),
        "IBSCBS_cClassTrib": _t(ibscbs, "cClassTrib"),
        "IBSCBS_vBC": _t(gibscbs, "vBC"),
        "IBSCBS_pIBSUF": p_ibsuf,
        "IBSCBS_vIBSUF": v_ibsuf,
        "IBSCBS_pIBSMun": p_ibsmun,
        "IBSCBS_vIBSMun": v_ibsmun,
        "IBSCBS_pCBS": p_cbs,
        "IBSCBS_vCBS": v_cbs,
    }


def _itens_de(inf_nfe):
    itens = []
    for det in inf_nfe.findall("nfe:det", NS):
        prod = det.find("nfe:prod", NS)
        imposto = det.find("nfe:imposto", NS)
        cst_icms, vbc_icms, picms, vicms = _icms_de(imposto) if imposto is not None else ("", "", "", "")
        cst_ipi, vipi = _ipi_de(imposto) if imposto is not None else ("", "")
        itens.append(ItemProduto(
            nItem=det.get("nItem", ""),
            cProd=_t(prod, "cProd"),
            xProd=_t(prod, "xProd"),
            NCM=_t(prod, "NCM"),
            CFOP=_t(prod, "CFOP"),
            uCom=_t(prod, "uCom"),
            qCom=_t(prod, "qCom"),
            vUnCom=_t(prod, "vUnCom"),
            vProd=_t(prod, "vProd"),
            CST_ICMS=cst_icms,
            vBC_ICMS=vbc_icms,
            pICMS=picms,
            vICMS=vicms,
            CST_IPI=cst_ipi,
            vIPI=vipi,
            **_ibscbs_de(det),
        ))
    return itens


def _totais_de(inf_nfe):
    total = inf_nfe.find("nfe:total", NS)
    icms_tot = total.find("nfe:ICMSTot", NS) if total is not None else None
    base = Totais() if icms_tot is None else Totais(
        vBC=_t(icms_tot, "vBC"),
        vICMS=_t(icms_tot, "vICMS"),
        vBCST=_t(icms_tot, "vBCST"),
        vST=_t(icms_tot, "vST"),
        vProd=_t(icms_tot, "vProd"),
        vFrete=_t(icms_tot, "vFrete"),
        vSeg=_t(icms_tot, "vSeg"),
        vDesc=_t(icms_tot, "vDesc"),
        vII=_t(icms_tot, "vII"),
        vIPI=_t(icms_tot, "vIPI"),
        vPIS=_t(icms_tot, "vPIS"),
        vCOFINS=_t(icms_tot, "vCOFINS"),
        vOutro=_t(icms_tot, "vOutro"),
        vNF=_t(icms_tot, "vNF"),
    )
    # Bloco IBSCBSSelTot (NT 2025.002-RTC v1.00): grupo PROPRIO, nao campos
    # soltos em ICMSTot. Busca recursiva (.//) porque a propria tabela da NT
    # tem pelo menos uma inconsistencia de coluna conhecida (ver comentario
    # na classe Totais) - sem o XSD para conferir, nao fixamos se o elemento
    # fica dentro ou fora de <total>.
    sel = inf_nfe.find(".//nfe:IBSCBSSelTot", NS)
    if sel is not None:
        gsel = sel.find("nfe:gSel", NS)
        gibs = sel.find("nfe:gIBS", NS)
        gibsuftot = gibs.find("nfe:gIBSUFTot", NS) if gibs is not None else None
        gibsmuntot = gibs.find("nfe:gIBSMunTot", NS) if gibs is not None else None
        gcbs = sel.find("nfe:gCBS", NS)
        gmono = sel.find("nfe:gMono", NS)
        base.vBCIS = _t(gsel, "vBCIS")
        base.vIS = _t(gsel, "vIS")
        base.vBCIBSCBS = _t(sel, "vBCIBSCBS")
        base.vIBSUF = _t(gibsuftot, "vIBSUF")
        base.vIBSMun = _t(gibsmuntot, "vIBSMun")
        base.vIBSTot = _t(gibs, "vIBSTot")
        base.vCBS = _t(gcbs, "vCBS")
        base.vTotIBSMono = _t(gmono, "vTotIBSMono")
        base.vTotCBSMono = _t(gmono, "vTotCBSMono")
        v_tot_nf = sel.find(".//nfe:vTotNF", NS)
        base.vTotNF_ibscbs = v_tot_nf.text.strip() if v_tot_nf is not None and v_tot_nf.text else ""
    else:
        # NT 2025.002-RTC v1.60 (dez/2026): IBSCBSSelTot(v1.00) foi dividido
        # em dois grupos IRMAOS, filhos diretos de W01 (<total>): ISTot(W31)
        # e IBSCBSTot(W34). Confirmado por leitura integral do PDF oficial
        # (tabela estrutural do Grupo W03, p.36-37; ver citacao no topo do
        # modulo).
        is_tot = inf_nfe.find(".//nfe:ISTot", NS)
        ibscbs_tot = inf_nfe.find(".//nfe:IBSCBSTot", NS)
        if is_tot is not None:
            base.vIS = _t(is_tot, "vIS")  # W33, filho direto de ISTot(W31)
            # vBCIS (W33 na v1.00) nao existe mais nesse nivel na v1.60 -
            # isso e esperado pela propria NT, nao e bug desta leitura.
        if ibscbs_tot is not None:
            gibs = ibscbs_tot.find("nfe:gIBS", NS)  # W36
            gibsuf = gibs.find("nfe:gIBSUF", NS) if gibs is not None else None  # W37
            gibsmun = gibs.find("nfe:gIBSMun", NS) if gibs is not None else None  # W42
            gcbs = ibscbs_tot.find("nfe:gCBS", NS)  # W50
            gmono = ibscbs_tot.find("nfe:gMono", NS)  # W57, filho de IBSCBSTot
            # gEstornoCred(W59e) e filho direto de IBSCBSTot(W34), IRMAO de
            # gMono - nao e um sub-grupo de gMono.
            gestorno = ibscbs_tot.find("nfe:gEstornoCred", NS)  # W59e
            base.vBCIBSCBS = _t(ibscbs_tot, "vBCIBSCBS")  # W35
            base.vIBSUF = _t(gibsuf, "vIBSUF")  # W41
            base.vIBSMun = _t(gibsmun, "vIBSMun")  # W46
            base.vIBSTot = _t(gibs, "vIBS")  # W47 (tag XML e "vIBS", nao "vIBSTot")
            base.vCBS = _t(gcbs, "vCBS")  # W56
            base.vTotIBSMono = _t(gmono, "vIBSMono")  # W58 (tag XML e "vIBSMono")
            base.vTotCBSMono = _t(gmono, "vCBSMono")  # W59 (tag XML e "vCBSMono")
            base.vIBSMonoReten = _t(gmono, "vIBSMonoReten")  # W59a
            base.vCBSMonoReten = _t(gmono, "vCBSMonoReten")  # W59b
            base.vIBSMonoRet = _t(gmono, "vIBSMonoRet")  # W59c
            base.vCBSMonoRet = _t(gmono, "vCBSMonoRet")  # W59d
            base.vIBSEstCred = _t(gestorno, "vIBSEstCred")  # W59f
            base.vCBSEstCred = _t(gestorno, "vCBSEstCred")  # W59g
    if not base.vTotNF_ibscbs:
        # W60: "vTotNF" (v1.00) ou "vNFTot" (v1.60) - em ambas as versoes,
        # filho direto de W01 (<total>). Busca tolerante aos dois nomes.
        v_tot = total.find("nfe:vTotNF", NS) if total is not None else None
        if v_tot is None or not (v_tot.text and v_tot.text.strip()):
            v_tot = total.find("nfe:vNFTot", NS) if total is not None else None
        if v_tot is not None and v_tot.text:
            base.vTotNF_ibscbs = v_tot.text.strip()
    return base


def ler_danfe_de_xml(xml_texto: str) -> DadosDanfe:
    """Le um XML ja autorizado (nfeProc, raiz NFe ou nfeProc) e monta DadosDanfe.

    Nao reutiliza adge_nf.nfe.parse_nfe(): parser novo e isolado.
    """
    try:
        raiz = ET.fromstring(xml_texto)
    except ET.ParseError as e:
        raise ErroDanfe(f"XML invalido: {e}") from e

    inf_nfe = raiz.find(".//nfe:infNFe", NS)
    if inf_nfe is None:
        raise ErroDanfe("XML nao contem infNFe (nao e uma NF-e modelo 55)")

    ide = inf_nfe.find("nfe:ide", NS)
    chave = inf_nfe.get("Id", "").replace("NFe", "")

    inf_prot = raiz.find(".//nfe:infProt", NS)
    nProt = _t(inf_prot, "nProt") if inf_prot is not None else ""
    dh_recbto = _t(inf_prot, "dhRecbto") if inf_prot is not None else ""

    inf_adic = inf_nfe.find("nfe:infAdic", NS)

    return DadosDanfe(
        chave=chave,
        numero=_t(ide, "nNF"),
        serie=_t(ide, "serie"),
        natureza=_t(ide, "natOp"),
        tp_nf=_t(ide, "tpNF"),
        dh_emi=_t(ide, "dhEmi"),
        dh_recbto=dh_recbto,
        nProt=nProt,
        emitente=_emitente_de(inf_nfe),
        destinatario=_destinatario_de(inf_nfe),
        itens=_itens_de(inf_nfe),
        totais=_totais_de(inf_nfe),
        inf_cpl=_t(inf_adic, "infCpl") if inf_adic is not None else "",
        inf_ad_fisco=_t(inf_adic, "infAdFisco") if inf_adic is not None else "",
    )


# --------------------------------------------------------------------------
# Geracao do PDF - layout simplificado em retrato (A4), baseado nas dimensoes
# e blocos do Anexo II (secoes 3.6-3.9). Nao reproduz pixel-a-pixel o layout
# oficial (isso exigiria mais trabalho de diagramacao); traz os blocos e
# campos nas posicoes/ordem corretas para uso como DANFE auxiliar interno.
#
# Estilo visual (23/12/2026, equivalente ao aplicado no DANFSe, funcoes
# compartilhadas de adge_nf.pdf_comum): moldura unica ao redor do conteudo
# de cada pagina + uma linha separadora na base de cada bloco (em vez de uma
# caixa fechada por bloco, que este modulo nunca desenhou) e destaque cinza
# atras do TITULO de cada bloco principal (nao no corpo/valor dos campos).
# Ver nota sobre o Anexo II no topo do modulo: nao ha, no texto do Anexo II,
# exigencia nem proibicao disso - a diagramacao pixel-exata fica no Anexo
# III (imagens), fora do escopo desta thread.
# --------------------------------------------------------------------------

def gerar_pdf_danfe(dados: DadosDanfe) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    largura, altura = A4
    margem = 10 * mm
    y = altura - margem
    y_pagina_inicio = y

    def y_mm_topo(y_pontos):
        """Converte a posicao Y do canvas (pontos, de baixo pra cima) para mm a
        partir do topo da pagina, convencao usada pelos helpers de
        adge_nf.pdf_comum."""
        return (altura - y_pontos) / mm

    def fechar_pagina():
        nonlocal y, y_pagina_inicio
        largura_mm = (largura - 2 * margem) / mm
        altura_mm = y_mm_topo(y) - y_mm_topo(y_pagina_inicio)
        if altura_mm > 0:
            desenhar_moldura(c, margem / mm, y_mm_topo(y_pagina_inicio), largura_mm, altura_mm)
        c.showPage()
        y = altura - margem
        y_pagina_inicio = y

    def linha(texto, tamanho=8, negrito=False, salto=4.0):
        nonlocal y
        c.setFont("Helvetica-Bold" if negrito else "Helvetica", tamanho)
        c.drawString(margem, y, texto)
        y -= salto * mm

    def titulo_bloco(texto, tamanho=9, salto=5.0):
        """Titulo de bloco principal (EMITENTE, DESTINATARIO etc.), com destaque
        cinza-claro so atras do proprio texto do rotulo."""
        nonlocal y
        fonte = "Helvetica-Bold"
        padding_mm = 1.0
        largura_destaque_mm = pdfmetrics.stringWidth(texto, fonte, tamanho) / mm + 2 * padding_mm
        desenhar_destaque(c, margem / mm, y_mm_topo(y) - 1.0, largura_destaque_mm, salto, cor=0.82)
        c.setFont(fonte, tamanho)
        c.drawString(margem + padding_mm * mm, y, texto)
        y -= salto * mm

    def separador():
        """Linha horizontal na base do bloco anterior (substitui a caixa fechada
        por bloco, que este modulo nunca desenhou)."""
        nonlocal y
        desenhar_linha(c, margem / mm, y_mm_topo(y), (largura - 2 * margem) / mm)
        y -= 2.0 * mm

    linha("DANFE - Documento Auxiliar da Nota Fiscal Eletronica", 11, True, 6)
    linha(f"NF-e no {dados.numero}  serie {dados.serie}  -  {dados.natureza}", 9, False, 5)
    linha(f"Emissao: {dados.dh_emi}", 8, False, 5)
    separador()

    titulo_bloco("EMITENTE")
    linha(f"{dados.emitente.xNome}  CNPJ/CPF: {dados.emitente.doc}  IE: {dados.emitente.IE}")
    e = dados.emitente.endereco
    linha(f"{e.xLgr}, {e.nro} {e.xCpl}  {e.xBairro}  {e.xMun}/{e.UF}  CEP {e.CEP}")
    separador()

    titulo_bloco("DESTINATARIO")
    linha(f"{dados.destinatario.xNome}  CNPJ/CPF: {dados.destinatario.doc}  IE: {dados.destinatario.IE}")
    ed = dados.destinatario.endereco
    linha(f"{ed.xLgr}, {ed.nro} {ed.xCpl}  {ed.xBairro}  {ed.xMun}/{ed.UF}  CEP {ed.CEP}")
    separador()

    titulo_bloco("CHAVE DE ACESSO")
    linha(dados.chave, 9)
    if validar_chave_acesso(dados.chave):
        barra = desenhar_codigo_barras_chave(dados.chave)
        barra.drawOn(c, margem, y - 13 * mm)
        y -= 16 * mm
    if dados.nProt:
        linha(f"Protocolo de autorizacao: {dados.nProt}  Recebimento: {dados.dh_recbto}")
    separador()

    titulo_bloco("PRODUTOS / SERVICOS")
    linha("Item  Codigo  Descricao  NCM  CFOP  Un  Qtd  Vl.Unit  Vl.Total  CST-ICMS  Vl.ICMS", 7, True, 4)
    for it in dados.itens:
        linha(f"{it.nItem}  {it.cProd}  {it.xProd[:40]}  {it.NCM}  {it.CFOP}  {it.uCom}  "
              f"{it.qCom}  {it.vUnCom}  {it.vProd}  {it.CST_ICMS}  {it.vICMS}", 7, False, 4)
        if any((it.IBSCBS_CST, it.IBSCBS_vIBSUF, it.IBSCBS_vIBSMun, it.IBSCBS_vCBS)):
            linha(f"   IBS/CBS - CST: {it.IBSCBS_CST}  cClassTrib: {it.IBSCBS_cClassTrib}  "
                  f"BC: {it.IBSCBS_vBC}  IBS-UF: {it.IBSCBS_vIBSUF}  IBS-Mun: {it.IBSCBS_vIBSMun}  "
                  f"CBS: {it.IBSCBS_vCBS}", 7, False, 4)
        if y < margem + 40 * mm:
            fechar_pagina()
    separador()

    t = dados.totais
    titulo_bloco("TOTAIS")
    linha(f"Base ICMS: {t.vBC}  Vl.ICMS: {t.vICMS}  Base ICMS-ST: {t.vBCST}  Vl.ICMS-ST: {t.vST}")
    linha(f"Vl.Produtos: {t.vProd}  Frete: {t.vFrete}  Seguro: {t.vSeg}  Desconto: {t.vDesc}  Outras: {t.vOutro}")
    linha(f"Vl.IPI: {t.vIPI}  Vl.NF: {t.vNF}")
    if any((t.vIBSUF, t.vIBSMun, t.vCBS, t.vIS, t.vTotIBSMono, t.vTotCBSMono, t.vTotNF_ibscbs)):
        linha("TOTAL DO IBS / CBS / IS (NT 2025.002-RTC / NT 2026.010 v1.00)", 8, True, 4)
        linha(f"IBS-UF: {t.vIBSUF}  IBS-Mun: {t.vIBSMun}  CBS: {t.vCBS}  IS: {t.vIS}  "
              f"IBS-Tot: {t.vIBSTot}", 7)
        linha(f"IBS-Mono: {t.vTotIBSMono}  CBS-Mono: {t.vTotCBSMono}  Total c/IBS-CBS-IS: {t.vTotNF_ibscbs}", 7)
        if any((t.vIBSMonoReten, t.vCBSMonoReten, t.vIBSMonoRet, t.vCBSMonoRet, t.vIBSEstCred, t.vCBSEstCred)):
            linha(f"IBS-Mono-Reten: {t.vIBSMonoReten}  CBS-Mono-Reten: {t.vCBSMonoReten}  "
                  f"IBS-Mono-Ret: {t.vIBSMonoRet}  CBS-Mono-Ret: {t.vCBSMonoRet}", 7)
            linha(f"IBS-Estorno-Cred: {t.vIBSEstCred}  CBS-Estorno-Cred: {t.vCBSEstCred}", 7)

    if dados.inf_cpl:
        separador()
        titulo_bloco("INFORMACOES COMPLEMENTARES")
        linha(dados.inf_cpl[:500], 7)

    fechar_pagina()
    c.save()
    return buf.getvalue()
