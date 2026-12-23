"""Extração de campos e seleção/montagem do DANFSe (NT 008 - SE/CGNFSe - DANFSe,
v1.03.01, 15/12/2026) a partir do XML da NFS-e já baixado pelo app.

Cobre os dois modelos da NT 008:
  - "padrao"  (Seção 2 / Anexo I): NFS-e comum, já formalizada por documento fiscal.
  - "especial" (Seção 3 / Anexo II): operações que são "novos fatos geradores" do
    IBS/CBS (locação/cessão/arrendamento de bens imóveis ou móveis, etc.), ainda sem
    documento fiscal anterior.

A escolha do modelo usa o código `cTribNac` da DPS, conforme a NT 007 - SE/CGNFS-e
v1.0 (07/02/2026), item 3(a) "Novos Fatos Geradores": ver `CODIGOS_NOVOS_FATOS_GERADORES`.
Confirmado contra um XML e um DANFSe reais (dados anonimizados, locação de
imóvel, cTribNac=99.03.01, 22/12/2026).

Cada campo tem, ao lado ou no nome, a referência do item da NT 008 de onde veio a
regra. Nada aqui foi inventado: onde o XML não traz o dado, o campo vai vazio, e quem
desenha decide a supressão do bloco (`blocos_suprimidos`), conforme o item 2.3/3.3.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .core import _achar, _local, _num, _txt
from .municipios_ibge import nome_municipio_uf

URL_CONSULTA_PUBLICA = "https://www.nfse.gov.br/ConsultaPublica/?tpc=1&chave="  # NT 008, item 2.4.3/3.4

# NT 007 - SE/CGNFS-e v1.0 (07/02/2026), item 3(a) "Novos Fatos Geradores" (p.7-8).
CODIGOS_NOVOS_FATOS_GERADORES = {
    "99.01.01": "Outros serviços sem incidência de ISSQN e ICMS",
    "99.02.01": "Operações com Bens Imateriais Não Classificados em Itens Anteriores",
    "99.03.01": "Locação de Bens Imóveis",
    "99.03.02": "Cessão Onerosa de Bens Imóveis",
    "99.03.03": "Arrendamento de Bens Imóveis",
    "99.03.04": "Servidão, Cessão de Uso ou de Espaço de Bens Imóveis",
    "99.03.05": "Permissão de Uso ou Direito de Passagem de Bens Imóveis",
    "99.04.01": "Locação de Bens Móveis",
}


def _so_digitos(codigo: str) -> str:
    return re.sub(r"\D", "", codigo or "")


# Mesmas chaves de CODIGOS_NOVOS_FATOS_GERADORES, só com os dígitos (sem pontos):
# confirmado em XML real (dados anonimizados, 22/12/2026) que o campo
# `cTribNac` vem gravado sem pontuação ("990301"), embora a NT 007 escreva o código
# com pontos ("99.03.01") só como notação de leitura. Comparar normalizando os dois
# lados evita um falso-negativo (DANFSe Especial sendo tratado como Padrão).
_CODIGOS_NOVOS_FATOS_GERADORES_DIGITOS = {_so_digitos(k): v for k, v in CODIGOS_NOVOS_FATOS_GERADORES.items()}


def modelo_danfse(c_trib_nac: str) -> str:
    """'especial' se cTribNac for um novo fato gerador (NT 007, item 3a); senão 'padrao'."""
    return "especial" if _so_digitos(c_trib_nac) in _CODIGOS_NOVOS_FATOS_GERADORES_DIGITOS else "padrao"


def descricao_novo_fato_gerador(c_trib_nac: str) -> str:
    return _CODIGOS_NOVOS_FATOS_GERADORES_DIGITOS.get(_so_digitos(c_trib_nac), "")


# ----------------------------------------------------------------------------- opções com descrição (NT 008, notas das tabelas 2.4.5/3.4.1)
# Abner/coordenador (achado na v5: "Não Optante" com "O" maiúsculo, oficial
# real tem "Não optante" minúsculo): confirmado por extração vetorial.
_OP_SIMPLES_NACIONAL = {"1": "Não optante", "2": "MEI", "3": "ME/EPP optante do Simples Nacional"}

_REGIME_APURACAO_TRIBUTARIA_SN = {
    "1": "Regime de apuração dos tributos federais e municipal pelo Simples Nacional",
    "2": "Regime de apuração dos tributos federais pelo Simples Nacional e dos tributos municipais fora do Simples Nacional",
    "3": "Regime de apuração dos tributos federais e municipal fora do Simples Nacional",
}

_REGIME_APURACAO_IBSCBS_SN = {"1": "Regime Regular", "2": "Regime de Caixa"}

_TIPO_TRIBUTACAO_ISSQN = {
    "1": "Operação tributável",
    "2": "Operação tributável com exigibilidade suspensa",
    "3": "Operação tributável - Exportação de serviço",
    "4": "Operação tributável - ISSQN por estimativa",
}

_TIPO_IMUNIDADE = {
    "1": "Livros, jornais, periódicos e o papel destinado a sua impressão",
    "2": "Templos de qualquer culto",
    "3": "Patrimônio, renda ou serviços dos partidos políticos, inclusive suas fundações",
    "4": "Patrimônio, renda ou serviços das entidades sindicais dos trabalhadores",
    "5": "Patrimônio, renda ou serviços das instituições de educação sem fins lucrativos",
    "6": "Patrimônio, renda ou serviços das instituições de assistência social sem fins lucrativos",
}

_SUSPENSAO_EXIGIBILIDADE = {"1": "Exigibilidade Suspensa por Decisão Judicial", "2": "Exigibilidade Suspensa por Processo Administrativo"}
_TIPO_RETENCAO_ISSQN = {"1": "Não Retido", "2": "Retido pelo Tomador", "3": "Retido pelo Intermediário"}

# Domínios do leiaute NFS-e Nacional (ANEXO_I-SEFIN_ADN-DPS_NFSe-SNNFSe_PRODREST-v1.02-20261210.xlsx,
# aba "LEIAUTE DPS_NFS-e 1.02", linhas 18/114/116 — não vêm da NT 008, que só pede
# "usar a descrição" sem listar os códigos).
_EMITENTE_DPS = {"1": "Prestador", "2": "Tomador", "3": "Intermediário"}
# No DANFSe Especial os blocos usam "Fornecedor"/"Adquirente" em vez de
# "Prestador"/"Tomador" (NT 008, item 3.1, blocos FORNECEDOR/ADQUIRENTE) — o campo
# "Emitente da NFS-e" (mesmo domínio tpEmit) segue a mesma troca de nome.
_EMITENTE_DPS_ESPECIAL = {"1": "Fornecedor", "2": "Adquirente", "3": "Intermediário"}
_SITUACAO_NFSE = {"100": "NFS-e Gerada", "102": "NFS-e de Decisão Judicial ou Administrativa",
                   "103": "NFS-e Avulsa", "107": "NFS-e MEI"}
_FINALIDADE_NFSE = {"0": "NFS-e regular", "1": "NFS-e de crédito", "2": "NFS-e de débito"}
_TIPO_BENEFICIO_MUNICIPAL = {"1": "Isenção", "2": "Redução", "3": "Crédito Outorgado/Presumido", "4": "Outros"}
# Domínio oficial (ANEXO_I-SEFIN_ADN-DPS_NFSe-SNNFSe_PRODREST-v1.02-20261210.xlsx,
# aba "LEIAUTE DPS_NFS-e 1.02", célula H352 — 10 opções, 0 a 9) — a versão anterior
# deste dicionário (3 opções, "1"-"3") estava incompleta e com os textos errados.
_DESC_CONTRIB_SOCIAIS_RETIDAS = {
    "0": "PIS/COFINS/CSLL Não Retidos",
    "1": "PIS/COFINS Retido",
    "2": "PIS/COFINS Não Retido",
    "3": "PIS/COFINS/CSLL Retidos",
    "4": "PIS/COFINS Retidos, CSLL Não Retido",
    "5": "PIS Retido, COFINS/CSLL Não Retido",
    "6": "COFINS Retido, PIS/CSLL Não Retido",
    "7": "PIS Não Retido, COFINS/CSLL Retidos",
    "8": "PIS/COFINS Não Retidos, CSLL Retido",
    "9": "COFINS Não Retido, PIS/CSLL Retidos",
}


def _opcao(mapa: dict, codigo: str) -> str:
    return mapa.get(str(codigo or "").strip(), "")


# ----------------------------------------------------------------------------- endereço (NT 008, Nota 1)
# `_achar`/`_txt` (core.py) percorrem toda a subárvore de `no` (via Element.iter()),
# então basta passar o nó do participante (emit/toma/dest/interm) direto: o leiaute
# aninha o endereço em `end` (xLgr/nro/xCpl/xBairro) e, dentro dele, `endNac`
# (cMun/CEP) — confirmado em XML real de produção (novembro/2026, nota nº 7).
def _endereco(no) -> str:
    """Concatena logradouro, número, complemento e bairro (Nota 1 do item 2.4.5/3.4.1)."""
    if no is None:
        return ""
    partes = [_txt(no, "xLgr"), _txt(no, "nro"), _txt(no, "xCpl"), _txt(no, "xBairro")]
    return ", ".join(p for p in partes if p)


def _municipio_uf(no) -> str:
    """"Município / Sigla UF" (NT 008, item 2.4.5, nota do campo: "o leiaute prevê a
    informação do código do município com 7 dígitos da Tabela do IBGE. Utilizar a
    descrição destes códigos. Concatenar o nome do município com a respectiva UF.").
    Usa `xCidade` quando presente (endereço no exterior); senão resolve o código
    IBGE (`cMun`) pela tabela oficial (ver `municipios_ibge.py`). Se a tabela não
    tiver o código, cai para o próprio código (melhor que ficar em branco)."""
    if no is None:
        return ""
    xcidade = _txt(no, "xCidade")
    if xcidade:
        uf = _txt(no, "UF")
        return f"{xcidade} / {uf}" if uf else xcidade
    cmun = _txt(no, "cMun")
    return nome_municipio_uf(cmun) or cmun


def _formatar_local_uf_pais(codigo_ibge: str, pais: str) -> str:
    """"Local/Sigla UF/País" (NT 008, item 2.4.5/3.4.1): concatena Município/UF
    (resolvidos pelo código IBGE) e País (código ISO2, ou "-" quando a operação é
    nacional) — formato confirmado por medição contra o DANFSe real do portal
    (XML real: "Cidade Exemplo / PR / -", com espaços ao redor da barra;
    23/12/2026, revisão do analista)."""
    municipio_uf = nome_municipio_uf(codigo_ibge) or codigo_ibge
    return f"{municipio_uf} / {pais or '-'}"


def _mascara_cep(cep: str) -> str:
    """NT 008, item 2.4.5/3.4.1, campo "Código IBGE/CEP": "Ex.: nnnnnnn / nn.nnn-nnn"
    — confirmado contra o DANFSe real do portal (nota 98: "86.041-180")."""
    d = _so_digitos(cep)
    return f"{d[:2]}.{d[2:5]}-{d[5:8]}" if len(d) == 8 else (cep or "")


def _ibge_cep(no) -> str:
    if no is None:
        return ""
    cmun = _txt(no, "cMun")
    cep = _mascara_cep(_txt(no, "CEP") or _txt(no, "cEndPost"))
    return " / ".join(p for p in (cmun, cep) if p)


def _participante(no, *, com_endereco: bool = True) -> dict:
    if no is None:
        return {}
    d = {
        "cnpj_cpf_nif": _txt(no, "CNPJ") or _txt(no, "CPF") or _txt(no, "NIF") or _txt(no, "cNaoNIF"),
        "indicador_municipal": _txt(no, "IM"),
        "telefone": _txt(no, "fone"),
        "nome": _txt(no, "xNome"),
        "email": _txt(no, "email"),
    }
    if com_endereco:
        d["municipio_uf"] = _municipio_uf(no)
        d["ibge_cep"] = _ibge_cep(no)
        d["endereco"] = _endereco(no)
    return d


# ----------------------------------------------------------------------------- extração principal
def extrair_campos_danfse(xml_texto) -> dict:
    """Lê o XML de uma NFS-e e devolve os campos do DANFSe (Padrão ou Especial,
    conforme `modelo_danfse`), na estrutura de blocos da NT 008. Um bloco com valor
    None indica bloco ausente no XML (a supressão é decidida por `blocos_suprimidos`,
    item 2.3/3.3 da NT 008)."""
    raiz = ET.fromstring(xml_texto.encode("utf-8") if isinstance(xml_texto, str) else xml_texto)
    inf = _achar(raiz, "infNFSe")
    if inf is None:
        raise ValueError("XML não é uma NFS-e (tag infNFSe não encontrada)")
    dps = _achar(inf, "infDPS")
    emit = _achar(inf, "emit")
    prest = _achar(dps, "prest")
    toma = _achar(dps, "toma")
    dest = _achar(dps, "dest")
    interm = _achar(dps, "interm")
    serv = _achar(dps, "serv")
    cserv = _achar(serv, "cServ") if serv is not None else None
    valores = _achar(dps, "valores")
    trib = _achar(valores, "trib") if valores is not None else None
    trib_mun = _achar(trib, "tribMun") if trib is not None else None
    trib_fed = _achar(trib, "tribFed") if trib is not None else None
    piscofins = _achar(trib_fed, "piscofins") if trib_fed is not None else None
    tot_trib = _achar(trib, "totTrib") if trib is not None else None
    # Confirmado no XML real da nota 98 (C:\Users\abner\Downloads\...NSD6.xml,
    # 22/12/2026): existem DOIS nós "IBSCBS" distintos. O de infDPS/IBSCBS traz os
    # dados DECLARADOS na DPS (cIndOp, imóvel, CST/cClassTrib); o de infNFSe/IBSCBS
    # (irmão de <emit>, não filho de infDPS) traz os valores APURADOS pelo fisco
    # (vBC, ajustes, alíquotas por UF/Município/CBS, totais). O bloco "Tributação
    # IBS/CBS" do DANFSe (NT 008, item 3.4.1) precisa dos dois.
    ibscbs = _achar(dps, "IBSCBS")
    ibscbs_apurado = _achar(inf, "IBSCBS")
    reg_trib = _achar(prest, "regTrib") if prest is not None else None

    chave = re.sub(r"^NFS", "", inf.get("Id", ""))
    c_trib_nac = _txt(cserv, "cTribNac")
    modelo = modelo_danfse(c_trib_nac)
    ibscbs_extraido = None if ibscbs is None and ibscbs_apurado is None else _extrair_ibscbs(
        ibscbs, ibscbs_apurado, valores, modelo,
    )

    campos: dict = {
        "modelo": modelo,  # "padrao" | "especial" — ver `modelo_danfse`
        "chave_acesso": chave,
        "url_qrcode": URL_CONSULTA_PUBLICA + chave if chave else "",
        # NT 008, item 2.4.3/3.4: o campo do cabeçalho é `ambGer` (ambiente gerador
        # da NFS-e), não `verAplic` (versão do aplicativo emissor) — confirmado na
        # tabela do item 2.4.5, linha "AMBIENTE GERADOR".
        "ambiente_gerador": _txt(inf, "ambGer"),
        # NT 008, item 2.4.5, linha "MUNICÍPIO" (quadro do cabeçalho): xLocEmi + UF
        # de emit/enderNac; "Não exibir, quando o item do cód. de tributação
        # nacional informado for 99" — ou seja, omitir no modelo Especial.
        "municipio_emitente_sigla_uf": (
            f"{_txt(inf, 'xLocEmi')} / {_txt(emit, 'UF')}" if _txt(inf, "xLocEmi") and _txt(emit, "UF")
            else _txt(inf, "xLocEmi")
        ),
        "tipo_ambiente": _txt(dps, "tpAmb"),  # 1 produção, 2 homologação ("NFS-e SEM VALIDADE JURÍDICA")
        "identificacao": {
            "chave": chave,
            "numero_nfse": _txt(inf, "nNFSe"),
            "competencia": _txt(dps, "dCompet"),
            # NT 008, item 2.4.5: "DATA E HORA DA EMISSÃO DA NFS-e" é a emissão do
            # próprio documento fiscal (infNFSe/dhProc), não a da DPS que o originou
            # (infDPS/dhEmi) — confirmado no XML real da nota 98: dhProc=13:06:48,
            # dhEmi=13:05:54 (a DPS é processada ~1 min antes da NFS-e ser gerada).
            "dh_emissao_nfse": _txt(inf, "dhProc") or _txt(dps, "dhEmi"),
            "numero_dps": _txt(dps, "nDPS"),
            "serie_dps": _txt(dps, "serie"),
            "dh_emissao_dps": _txt(dps, "dhEmi"),
            "emitente_nfse": _opcao(_EMITENTE_DPS_ESPECIAL if modelo == "especial" else _EMITENTE_DPS, _txt(dps, "tpEmit")) or _txt(dps, "tpEmit"),
            "situacao_nfse": _opcao(_SITUACAO_NFSE, _txt(inf, "cStat")) or _txt(inf, "cStat"),
            "finalidade_nfse": _opcao(_FINALIDADE_NFSE, _txt(dps, "finNFSe")) or _txt(dps, "finNFSe"),
        },
        "prestador": {
            # identidade/endereço vêm de `emit` (infNFSe/emit); IM/telefone/email, de `prest`
            # (infDPS/prest) quando presentes — confirmado em XML real de produção (nov/2026, nota 7):
            # `emit` não tem IM, e `prest` não tem xNome/endereço.
            **_participante(emit),
            **{k: v for k, v in _participante(prest, com_endereco=False).items() if v},
            "simples_nacional_data_competencia": _opcao(_OP_SIMPLES_NACIONAL, _txt(reg_trib, "opSimpNac")),
            "regime_apuracao_tributaria_sn": _opcao(_REGIME_APURACAO_TRIBUTARIA_SN, _txt(reg_trib, "regApTribSN")),
            "reg_apuracao_ibscbs_sn": _opcao(_REGIME_APURACAO_IBSCBS_SN, _txt(reg_trib, "regApIBSCBSSN")),
            "_opsimpnac_codigo": _txt(reg_trib, "opSimpNac"),
        },
        "tomador": _participante(toma) if toma is not None else None,
        "destinatario": _participante(dest) if dest is not None else None,
        "destinatario_e_proprio_tomador": _txt(dps, "indDest") == "0",
        "intermediario": _participante(interm) if interm is not None else None,
        "servico": {
            "codigo_tributacao_nacional": c_trib_nac,
            "codigo_tributacao_municipal": _txt(cserv, "cTribMun"),
            "codigo_nbs": _txt(cserv, "cNBS"),
            # NT 008, item 3.1.1: "Descrição do Código da NBS" — confirmado no XML
            # real da nota 98: <xNBS> é filho direto de infNFSe (não de cServ).
            "descricao_nbs": _txt(inf, "xNBS"),
            # NT 008, item 2.4.5/3.4.1, campo "Local da Prestação/Sigla UF/País":
            # "Concatenar Município/UF/País". Confirmado contra o PDF real do
            # portal (dados anonimizados: "Cidade Exemplo/PR/-") que o Município/UF vem resolvido
            # pelo código IBGE (cLocPrestacao), não pelo texto cru xLocPrestacao
            # (que no XML real não traz a UF, só o nome do município) — e o país
            # aparece como "-" quando não há cPaisPrestacao (operação nacional).
            "local_prestacao": _formatar_local_uf_pais(_txt(serv, "cLocPrestacao"), _txt(serv, "cPaisPrestacao")) if serv is not None else "",
            "descricao_tributacao": _txt(inf, "xTribNac") or _txt(cserv, "xTribMun"),
            "descricao_servico": _txt(cserv, "xDescServ"),
            "descricao_atividade_sn": _txt(cserv, "cAtvSN"),
            "descricao_novo_fato_gerador": descricao_novo_fato_gerador(c_trib_nac),
        },
        "tributacao_municipal": None if modelo == "especial" or trib_mun is None else {
            "tipo_tributacao_issqn": _opcao(_TIPO_TRIBUTACAO_ISSQN, _txt(trib_mun, "tribISSQN")),
            "regime_especial_tributacao": _txt(reg_trib, "regEspTrib"),
            "tipo_imunidade": _opcao(_TIPO_IMUNIDADE, _txt(trib_mun, "tpImunidade")),
            "suspensao_exigibilidade": _opcao(_SUSPENSAO_EXIGIBILIDADE, _txt(trib_mun, "tpSusp")),
            "numero_processo_suspensao": _txt(trib_mun, "nProcesso"),
            "beneficio_municipal": _opcao(_TIPO_BENEFICIO_MUNICIPAL, _txt(trib_mun, "tpBM")),
            "calculo_bm": _txt(valores, "vCalcBM") or _txt(valores, "vRedBCBM"),
            "total_ajustes_deducoes_reducoes": _txt(valores, "vAjusteBCISSQN") or _txt(valores, "vAjusteBCISSQNComExt"),
            "desconto_incondicionado": _txt(valores, "vDescIncond"),
            "bc_issqn": _txt(valores, "vBC"),
            "aliquota_aplicada": _txt(valores, "pAliqAplic"),
            "retencao_issqn": _opcao(_TIPO_RETENCAO_ISSQN, _txt(trib_mun, "tpRetISSQN")),
            "issqn_apurado": _txt(valores, "vISSQN"),
        },
        "tributacao_federal": None if trib_fed is None else {
            "irrf": _txt(trib_fed, "vRetIRRF"),
            "contribuicao_previdenciaria_retida": _txt(trib_fed, "vRetCP"),
            "contribuicoes_sociais_retidas": _txt(trib_fed, "vRetCSLL") or _txt(piscofins, "vRetCSLL"),
            "pis_debito_apuracao_propria": "0,00" if _txt(piscofins, "tpRetPisCofins") == "1" else _txt(piscofins, "vPis"),
            "cofins_debito_apuracao_propria": "0,00" if _txt(piscofins, "tpRetPisCofins") == "1" else _txt(piscofins, "vCofins"),
            # ANEXO I oficial (célula H352): domínio escrito como "código - texto"
            # (ex.: "0 - PIS/COFINS/CSLL Não Retidos") — mantém o prefixo do código.
            "descricao_contrib_sociais_retidas": (
                f"{_txt(piscofins, 'tpRetPisCofins')} - {_opcao(_DESC_CONTRIB_SOCIAIS_RETIDAS, _txt(piscofins, 'tpRetPisCofins'))}"
                if _opcao(_DESC_CONTRIB_SOCIAIS_RETIDAS, _txt(piscofins, "tpRetPisCofins")) else ""
            ),
        },
        "ibscbs": ibscbs_extraido,
        # NT 008, item 2.1.13/3.1.5 "Dados do Valor Total da NFS-e" (p. 21/29):
        # Valor da Operação/Serviço; Desconto Incondicionado; Desconto Condicionado;
        # Total das Retenções (ISSQN/Federais) [Padrão] ou Federais [Especial]
        # (vTotalRet); Valor Líquido da NFS-e (vLiq); Total do IBS/CBS
        # (vIBSTot+vCBS); Valor Líquido da NFS-e + IBS/CBS (vTotNF, ou o próprio
        # vLiq se não houver grupo IBSCBS).
        "valor_total": {
            "valor_operacao_servico": _txt(valores, "vServ") or _txt(_achar(valores, "vServPrest"), "vServ"),
            "desconto_incondicionado": _txt(valores, "vDescIncond"),
            "desconto_condicionado": _txt(valores, "vDescCond"),
            "total_retencoes": _txt(valores, "vTotalRet"),
            "valor_liquido_nfse": _txt(inf, "vLiq"),
            "total_ibscbs": (
                str(_num(ibscbs_extraido["valor_total_apurado_ibs"]) + _num(ibscbs_extraido["valor_total_apurado_cbs"]))
                if ibscbs_extraido else ""
            ),
            "valor_liquido_nfse_mais_ibscbs": (
                ibscbs_extraido["valor_total_operacao_ibscbs"] if ibscbs_extraido and ibscbs_extraido.get("valor_total_operacao_ibscbs")
                else _txt(inf, "vLiq")
            ),
        },
        "informacoes_complementares": _txt(dps, "xInfComp") or _txt(inf, "xInfComp"),
        "totais_aproximados_tributos": _texto_totais_aproximados(tot_trib),
        "cancelada": False,
        "substituida_chave": _txt(dps, "chSubstda"),
    }

    if modelo == "especial":
        campos["imoveis"] = _extrair_imoveis(ibscbs)
        campos["bens_moveis"] = _extrair_bens_moveis(ibscbs)
        campos["condominios"] = _extrair_condominios(ibscbs)

    return campos


def _extrair_ibscbs(ibscbs, ibscbs_apurado, valores_dps, modelo) -> dict:
    """Bloco IBS/CBS (NT 008, item 2.1.10/2.1.11 no Padrão; 3.1.1/3.4.1 "Tributação
    IBS/CBS" no Especial). `ibscbs` é o nó DECLARADO (infDPS/IBSCBS: cIndOp, imóvel,
    valores/trib/CST+cClassTrib); `ibscbs_apurado` é o nó APURADO (infNFSe/IBSCBS,
    irmão de <emit>: valores/vBC, ajustes, alíquotas por UF/Município/CBS, totais em
    totCIBS) — confirmados contra o XML real da NFS-e 98 (locação de imóvel,
    22/12/2026; caminhos abaixo testados contra esse XML, não contra o XSD completo
    da NT 008, que não foi lido por inteiro para este grupo)."""
    valores_ap = _achar(ibscbs_apurado, "valores") if ibscbs_apurado is not None else None
    uf = _achar(valores_ap, "uf") if valores_ap is not None else None
    mun = _achar(valores_ap, "mun") if valores_ap is not None else None
    fed = _achar(valores_ap, "fed") if valores_ap is not None else None
    tot = _achar(ibscbs_apurado, "totCIBS") if ibscbs_apurado is not None else None
    gibs = _achar(tot, "gIBS") if tot is not None else None
    gcbs = _achar(tot, "gCBS") if tot is not None else None
    valores_decl = _achar(ibscbs, "valores") if ibscbs is not None else None
    simp = _achar(valores_decl, "gTribSN") if valores_decl is not None else None
    # NT 008, item 2.1.10 (Padrão)/3.1.1 (Especial), campo "Ajustes da Base de
    # Cálculo": soma de vDescIncond+vCalcAjusteBCIBSCBS+vISSQN+vPIS+vCOFINS+
    # (vAjusteBCIBSCBSComExt) no Padrão, trocando vISSQN por vCalcAjusteBCLocImoveis
    # no Especial — "resultado pode ser positivo ou negativo, mas sempre apresentado
    # sem sinal algébrico" (texto oficial). Confirmado batendo exatamente com o
    # DANFSe real da nota 98 (R$ 698,14 = 0 + 0 + 652,52 + 8,12 + 37,50 + 0).
    termo_especifico = _txt(valores_ap, "vCalcAjusteBCLocImoveis") if modelo == "especial" else _txt(valores_dps, "vISSQN")
    ajustes_bc = (
        _num(_txt(valores_dps, "vDescIncond"))
        + _num(_txt(valores_ap, "vCalcAjusteBCIBSCBS"))
        + _num(termo_especifico)
        + _num(_txt(valores_dps, "vPis"))
        + _num(_txt(valores_dps, "vCofins"))
        + _num(_txt(valores_ap, "vAjusteBCIBSCBSComExt"))
    )
    return {
        # Abner/coordenador (achado na v5: "200/200027" sem espaço, oficial
        # real tem "200 / 200027"): mesmo padrão de espaçamento em torno da
        # barra já usado em "Indicador de Operação / Código IBGE Incidência /
        # Município Incidência / Sigla UF" e nos percentuais de alíquota.
        "cst_cclasstrib": " / ".join(p for p in (_txt(ibscbs, "CST"), _txt(ibscbs, "cClassTrib")) if p),
        "indicador_operacao": _txt(ibscbs, "cIndOp"),
        "codigo_localidade_incidencia": _txt(ibscbs_apurado, "cLocalidadeIncid"),
        # "Município Incidência/Sigla UF": resolvido pelo código IBGE
        # (cLocalidadeIncid), não o texto cru xLocalidadeIncid (sem UF) — mesmo
        # critério confirmado para o campo "Local da Operação" (ver
        # _formatar_local_uf_pais), contra o DANFSe real do portal.
        "municipio_incidencia_uf": nome_municipio_uf(_txt(ibscbs_apurado, "cLocalidadeIncid")) or _txt(ibscbs_apurado, "xLocalidadeIncid"),
        "bc_apos_ajustes": _txt(valores_ap, "vBC"),
        "ajustes_bc": f"{abs(ajustes_bc):.2f}" if ajustes_bc else "",
        "aliquota_ibs_uf": _txt(uf, "pIBSUF"),
        "reducao_aliquota_ibs_uf": _txt(uf, "pRedAliqUF"),
        "aliq_efetiva_estadual_ibs": _txt(uf, "pAliqEfetUF"),
        "aliquota_ibs_mun": _txt(mun, "pIBSMun"),
        "reducao_aliquota_ibs_mun": _txt(mun, "pRedAliqMun"),
        "aliq_efetiva_municipal_ibs": _txt(mun, "pAliqEfetMun"),
        "aliquota_cbs": _txt(fed, "pCBS"),
        "reducao_aliquota_cbs": _txt(fed, "pRedAliqCBS"),
        "aliquota_efetiva_cbs": _txt(fed, "pAliqEfetCBS"),
        "valor_apurado_estadual_ibs": _txt(gibs, "vIBSUF"),
        "valor_apurado_municipal_ibs": _txt(gibs, "vIBSMun"),
        "valor_total_apurado_ibs": _txt(gibs, "vIBSTot"),
        "valor_total_apurado_cbs": _txt(gcbs, "vCBS"),
        "valor_total_operacao_ibscbs": _txt(tot, "vTotNF"),
        "receita_bruta_sn": _txt(simp, "vReceitaBrutaSN"),
        "aliq_total_ibs_sn": _txt(simp, "pIBSSN"),
        "valor_apurado_ibs_sn": _txt(simp, "vIBSSN"),
        "aliq_cbs_sn": _txt(simp, "pCBSSN"),
        "valor_apurado_cbs_sn": _txt(simp, "vCBSSN"),
    }


def _extrair_imoveis(ibscbs) -> list:
    """Dados do(s) Imóvel(is) Objeto da Operação (NT 008, item 3.1.2), caminho
    `.../IBSCBS/imovel/`. Até 5 registros exibidos (Nota 5 do item 3.4.1)."""
    if ibscbs is None:
        return []
    out = []
    for imovel in [e for e in ibscbs if _local(e.tag) == "imovel"]:
        loc = _achar(imovel, "gLocacao")
        _cmun_imovel = _txt(imovel, "cMun")
        # NT 008, item 3.4.1, linha "CÓDIGO IBGE / MUNICÍPIO / SIGLA UF": "Concatenar
        # o código do município (nnnnnnn), o nome do município e a respectiva UF da
        # Tabela do IBGE. Ex.: 1234567 / Município / UF."
        _nome_uf_imovel = nome_municipio_uf(_cmun_imovel)
        # Analista Revisor (23/12/2026, 2ª rodada): o campo "CIB(s)/Endereço(s)"
        # do PDF oficial real (nota 98) termina com ", CEP nn.nnn-nnn" quando o
        # endereço é usado (sem CIB) — confirmado por extração de texto
        # ("Rua Exemplo, 338, Frente, Bairro Exemplo, CEP 86.042-160").
        _end_imovel = _achar(imovel, "end")
        _endereco_imovel = _endereco(_end_imovel)
        if _endereco_imovel:
            _cep_imovel = _mascara_cep(_txt(_end_imovel, "CEP") or _txt(_end_imovel, "cEndPost"))
            if _cep_imovel:
                _endereco_imovel = f"{_endereco_imovel}, CEP {_cep_imovel}"
        out.append({
            "codigo_ibge_municipio_uf": (f"{_cmun_imovel} / {_nome_uf_imovel}" if _nome_uf_imovel else _cmun_imovel),
            "data_vencimento_original": _txt(loc, "dVencOrig") or _txt(imovel, "dVencOrig"),
            "percentual_copropriedade": _txt(loc, "pCopropriedade"),
            "valor_total_operacao_bem_imovel": _txt(loc, "vTotOper"),
            "valor_total_desconto_incondicionado": _txt(loc, "vDescIncondTot"),
            "valor_total_desconto_condicionado": _txt(loc, "vDescCondTot"),
            "cib_endereco": _txt(imovel, "cCIB") or _endereco_imovel,
            "inscricao_imobiliaria": _txt(imovel, "inscImobFisc"),
        })
    return out[:5]


def _extrair_bens_moveis(ibscbs) -> list:
    """Dados do(s) Bem(ns) Móvel(is) Objeto da Operação (NT 008, item 3.1.3), caminho
    `.../IBSCBS/bensMoveis/`. Até 10 registros exibidos (Nota 6 do item 3.4.1)."""
    if ibscbs is None:
        return []
    out = []
    for bem in [e for e in ibscbs if _local(e.tag) == "bensMoveis"]:
        out.append({
            "codigo_ncm": _txt(bem, "cNCMBemMovel"),
            "descricao": _txt(bem, "xNCMBemMovel"),
            "quantidade": _txt(bem, "qtdNCMBemMovel"),
        })
    return out[:10]


def _extrair_condominios(ibscbs) -> dict | None:
    """Dados das Operações de Condomínios (NT 008, item 3.1.4), caminho
    `.../IBSCBS/condominios/`."""
    if ibscbs is None:
        return None
    cond = _achar(ibscbs, "condominios")
    if cond is None:
        return None
    cobrancas = [{"tipo": _txt(g, "tpCobranca"), "descricao": _txt(g, "xTpCobranca"), "valor": _txt(g, "vCobranca")}
                 for g in cond if _local(g.tag) == "gCobranca"][:5]
    descontos = [{"tipo": _txt(g, "tpDesconto"), "descricao": _txt(g, "xTpDesconto"), "valor": _txt(g, "vDesconto")}
                 for g in cond if _local(g.tag) == "gDesconto"][:5]
    return {
        "data_vencimento_original": _txt(cond, "dVencOrig"),
        "cobrancas": cobrancas,
        "descontos": descontos,
    }


def _fmt_pct_br(valor: str) -> str:
    try:
        return f"{float(str(valor).replace(',', '.')):.2f}".replace(".", ",") + "%"
    except (TypeError, ValueError):
        return f"{valor}%"


def _texto_totais_aproximados(tot_trib) -> str:
    """Nota 12 (2.4.5)/Nota 10 (3.4.1): obrigatório constar, em R$ ou %. Só com
    `pTotTribSN` (Simples Nacional), usa a forma alternativa "Alíquota no Simples
    Nacional: %". Confirmado no XML real da nota 98: os percentuais ficam em
    infDPS/valores/trib/totTrib/pTotTrib/{pTotTribFed,pTotTribEst,pTotTribMun} — não
    em vTotTribFed/Est/Mun (grupo de valores absolutos em R$, também previsto pela
    NT 008 mas não visto em nenhum XML real até agora)."""
    if tot_trib is None:
        return ""
    p_sn = _txt(tot_trib, "pTotTribSN")
    if p_sn:
        return f"Alíquota no Simples Nacional: {_fmt_pct_br(p_sn)}"
    p_tot = _achar(tot_trib, "pTotTrib")
    if p_tot is not None:
        partes = []
        for rotulo, tag in (("Federais", "pTotTribFed"), ("Estaduais", "pTotTribEst"), ("Municipais", "pTotTribMun")):
            v = _txt(p_tot, tag)
            if v != "":
                partes.append(f"{rotulo}: {_fmt_pct_br(v)}")
        if partes:
            return "Totais Aproximados dos Tributos cfe. Lei nº 12.741/2012: " + "; ".join(partes)
    partes = []
    for rotulo, tag in (("Federais", "vTotTribFed"), ("Estaduais", "vTotTribEst"), ("Municipais", "vTotTribMun")):
        v = _txt(tot_trib, tag)
        if v:
            partes.append(f"{rotulo}: R$ {v}")
    if not partes:
        return ""
    return "Totais Aproximados dos Tributos cfe. Lei nº 12.741/2012: " + "; ".join(partes)


# ----------------------------------------------------------------------------- supressão de blocos (NT 008, item 2.3/3.3)
def blocos_suprimidos(campos: dict) -> set:
    """Nomes de bloco a suprimir, conforme as regras do item 2.3 (Padrão, aplicadas
    "no que couber" ao Especial pelo item 3.3) da NT 008.

    Indicador Municipal (Inscrição): a NT 008 (p.27) manda OMITIR essa coluna no
    DANFSe Especial para todos os participantes. Decisão do Abner (22/12/2026):
    seguir estritamente o manual — sem opção alternativa para reproduzir o que o
    DANFSe real do portal mostrava (ele exibia a coluna em branco; não seguir)."""
    suprimidos = set()
    if not campos.get("tomador"):
        suprimidos.add("tomador")
    if campos.get("destinatario_e_proprio_tomador") or not campos.get("destinatario"):
        suprimidos.add("destinatario")
    if not campos.get("intermediario"):
        suprimidos.add("intermediario")
    if campos.get("modelo") == "especial" or campos.get("tributacao_municipal") is None:
        suprimidos.add("tributacao_municipal")  # Especial nunca mostra (3.1, nota do item 3), ou "não sujeita" no Padrão
    if campos.get("prestador", {}).get("_opsimpnac_codigo") == "1":  # Não Optante (2.3.3/3.3)
        suprimidos.add("simples_nacional")
    if campos.get("ibscbs") is None:
        suprimidos.add("ibscbs")
    if campos.get("modelo") == "especial":
        suprimidos.add("indicador_municipal")  # NT 008 p.27 — ver docstring acima
    return suprimidos
