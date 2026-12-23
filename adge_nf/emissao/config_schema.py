"""Schema versionado da configuração fixa de emissão de NFS-e por empresa (V2.0).

Fica em `empresa["emissao"]`, ao lado de `empresa["fiscal"]` (simulação de regimes, não mexe aqui).
Este módulo só define a forma dos dados e migrações entre versões: não faz nenhuma chamada à API
da NFS-e Nacional nem monta a DPS (isso é do motor de emissão).

Campos e enums batidos com o leiaute oficial da DPS em produção (anexo_i-sefin_adn-dps_nfse-snnfse-v1-01-20260209.xlsx,
lido pela thread de pesquisa, não de memória): `TRIB_ISSQN` (`tribMun/tribISSQN`), `TP_RET_ISSQN` (`tribMun/tpRetISSQN`)
e `TP_RET_PISCOFINS` (`tribFed/piscofins/tpRetPisCofins`, 0-9 — confirmado pela thread do motor de emissão direto no
XSD oficial, `TSTipoRetPISCofins` em `tiposSimples_v1.01.xsd`). `cst_pis`/`cst_cofins` ainda ficam texto livre: o CST
não é uma faixa contínua (é uma lista fechada de 34 valores confirmada no XSD, `TSTipoCST`) — vira combobox quando
tivermos as descrições de cada código.

IBS/CBS (reforma tributária): cada perfil tem sua configuração GERAL de IBS/CBS (`perfil["ibscbs"]`,
ver `ibscbs_padrao()` abaixo, Etapa 4.2) — cClassTrib/CST, destinatário diferente e se a operação
envolve bem imóvel, porque isso é igual em toda nota do perfil. Os dados que variam de imóvel para
imóvel (município, inscrição imobiliária, CIB, copropriedade) NÃO ficam no perfil (Etapa 4.4):
cada imóvel é o cadastro de um tomador (ver o caso real que motivou isto — duas casas da mesma pessoa, dois
cadastros), com seu próprio `endereco` (município já está ali) e seu `imovel` (`imovel_padrao()`).
`aplicar_ibscbs_padrao()` preenche a parte geral a partir do perfil; `aplicar_imovel_do_tomador()`
preenche a parte do imóvel a partir do tomador casado — as duas só quando o `Lancamento` ainda não
tiver nada preenchido nesses campos (import de planilha/documento), nunca sobrescrevendo uma
escolha explícita já feita no lançamento manual.
"""
from __future__ import annotations

import copy
import re
import uuid

from . import dados_oficiais as do

VERSAO_ATUAL = 5
"""v1 -> v2: adiciona `versao_leiaute` (`dps.montar_xml`, Etapa 1.1 do PLANO-ATUALIZACAO-FISCAL.md),
preenchido com `"1.01"` nas configs existentes pela migração — nenhuma empresa muda de leiaute
sozinha.

v2 -> v3: adiciona `ambiente` (Etapa 5.2 do PLANO-ATUALIZACAO-FISCAL.md) — escolhe o par
host/leiaute de transmissão (`"1"` = Ambiente 1, produção atual, leiaute `"1.01"`; `"2"` =
Ambiente 2, endpoint `/v2/` ainda não confirmado pela Etapa 5.1, leiaute `"1.02"`). A migração
preenche `"1"` nas configs existentes — nenhuma empresa muda de ambiente sozinha; só a tela de
configuração (`ui_configuracao.py`) troca `ambiente` e `versao_leiaute` juntos, nunca um sem o
outro.

v3 -> v4: adiciona `perfil["ibscbs"]` (Etapa 4.2 do PLANO-ATUALIZACAO-FISCAL.md) — configuração de
IBS/CBS por perfil de serviço, desligada por padrão; a migração preenche o padrão em quem não
tinha o campo, sem alterar nenhum perfil já configurado.

v4 -> v5: adiciona `tomador["imovel"]` (Etapa 4.4) e tira do `perfil["ibscbs"]` os campos que
variavam por imóvel (município, inscrição, CIB, copropriedade, valor, ajustes, bens móveis) —
ficam só `incluir`/`cclasstrib`/`ind_dest`/`dest_nome`/`dest_documento`/`imovel` (o liga/desliga).
A migração preenche `imovel_padrao()` em quem não tinha o campo e remove do perfil os campos que
saíram (`ibscbs_padrao()` não os devolve mais, então o merge `{**ibscbs_padrao(), **existente}` já
deixa de reintroduzi-los; os valores antigos ficam ignorados, não apagados do arquivo, até a
configuração ser salva de novo)."""

AMBIENTES = {
    "1": "Ambiente 1 — produção atual (leiaute 1.01)",
    "2": "Ambiente 2 — novo endpoint /v2/, leiaute 1.02 (piloto, endpoint não confirmado)",
}

TRIB_ISSQN = {
    1: "Operação tributável",
    2: "Imunidade",
    3: "Exportação de serviço",
    4: "Não incidência",
}

TP_RET_ISSQN = {
    1: "Não retido",
    2: "Retido pelo tomador",
    3: "Retido pelo intermediário",
}

TP_RET_PISCOFINS = {
    0: "PIS/COFINS/CSLL não retidos",
    1: "PIS/COFINS retidos",
    2: "PIS/COFINS não retidos",
    3: "PIS/COFINS/CSLL retidos",
    4: "PIS/COFINS retidos, CSLL não retido",
    5: "PIS retido, COFINS/CSLL não retido",
    6: "COFINS retido, PIS/CSLL não retido",
    7: "PIS não retido, COFINS/CSLL retidos",
    8: "PIS/COFINS não retidos, CSLL retido",
    9: "COFINS não retido, PIS/CSLL retidos",
}

REGIMES = {
    "mei": "MEI",
    "simples": "Simples Nacional (ME/EPP)",
    "presumido": "Lucro Presumido",
    "real": "Lucro Real",
}

REGIME_ESPECIAL_TRIBUTACAO = {
    0: "Nenhum",
    1: "Ato Cooperado (Cooperativa)",
    2: "Estimativa",
    3: "Microempresa Municipal",
    4: "Notário ou Registrador",
    5: "Profissional Autônomo",
    6: "Sociedade de Profissionais",
    9: "Outros",
}
"""`prest/regTrib/regEspTrib` (leiaute oficial, `TSRegEspTrib`) — 0 é o padrão (nenhum regime
especial); os demais só se aplicam a empresas que realmente se encaixam nessas categorias."""

CST_PISCOFINS_VALIDOS = frozenset((
    "00", "01", "02", "03", "04", "05", "06", "07", "08", "09", "49", "50", "51", "52", "53", "54", "55", "56",
    "60", "61", "62", "63", "64", "65", "66", "67", "70", "71", "72", "73", "74", "75", "98", "99",
))
"""Lista fechada de 34 códigos de CST do PIS/COFINS, confirmada pela thread do motor de emissão
direto no XSD oficial (`TSTipoCST`, `tiposSimples_v1.01.xsd`) — não é uma faixa contínua 00-99."""

PIS_COFINS_REGIMES = {
    "cumulativo": "Cumulativo",
    "nao_cumulativo": "Não cumulativo",
}

DESCRICAO_MODOS = {
    "fixo": "Texto fixo, sem alterações",
    "mes_ano": "Troca {MES}/{ANO} pela competência a cada emissão",
}

TOMADOR_DESCRICAO_MODOS = {
    "herdar": "Usar a descrição do perfil",
    "fixo": "Texto fixo deste tomador",
    "mes_ano": "Texto deste tomador, trocando {MES}/{ANO}",
}

TOMADOR_INFO_MODOS = {
    "herdar": "Usar as informações complementares do perfil",
    "fixo": "Texto fixo deste tomador",
}

MODOS_IDENTIFICACAO = {
    "documento": "Só documento (CPF/CNPJ) — o endereço vem do cadastro do tomador",
    "endereco": "Documento e endereço completo (precisa constar na nota, ex.: locação de imóvel)",
}
TOMADOR_IDENTIFICACAO_MODOS = {"herdar": "Usar o padrão da empresa", **MODOS_IDENTIFICACAO}

MOTIVOS_SUBSTITUICAO = {
    "01": "Desenquadramento de NFS-e do Simples Nacional",
    "02": "Enquadramento de NFS-e no Simples Nacional",
    "03": "Inclusão Retroativa de Imunidade/Isenção para NFS-e",
    "04": "Exclusão Retroativa de Imunidade/Isenção para NFS-e",
    "05": "Rejeição de NFS-e pelo tomador ou pelo intermediário se responsável pelo recolhimento do tributo",
    "99": "Outros",
}
"""`infoDPS/subst/cMotivo` (leiaute oficial, `TSCodJustSubst`) — só usado quando esta nota
substitui uma NFS-e anterior (chave de 50 dígitos em `subst/chSubstda`)."""

NIF_MOTIVOS = {
    "0": "Não informado na nota de origem",
    "1": "Dispensado do NIF",
    "2": "Não exigência do NIF",
}
"""`toma/cNaoNIF` (leiaute oficial, `TSCodNaoNIF`) — só usado quando o tomador é estrangeiro, não
tem CPF/CNPJ nem NIF, e algum desses motivos justifica a ausência."""

# --------------------------------------------------------------------------------------- IBS/CBS
"""Grupo `DPS/infDPS/IBSCBS` (reforma tributária, LC 214/2025 com redação da LC 227/2026). Campos e
enums batidos com o XSD oficial de PRODUÇÃO RESTRITA/homologação (NFSe-ESQUEMAS_XSD-PRODREST-v1.01-20261020,
baixado de gov.br/nfse/.../documentacao-tecnica/producao-restrita em 20/11/2026) — esse grupo ainda
NÃO existe no XSD de produção vigente (ver tests/fixtures/xsd_ibscbs/README.md). Alguns campos do
leiaute v1.04.01 (condomínios, pagamento vinculado/PSP, indZFMALC, indDoacao, estorno de crédito,
pagamento antecipado) não existem em NENHUM XSD oficial publicado até agora — ficam de fora da
emissão, só reservados aqui quando citado nos comentários."""

IBSCBS_IND_FINAL = {
    "0": "Não (operação normal, não é uso/consumo pessoal)",
    "1": "Sim (uso ou consumo pessoal, art. 57)",
}

IBSCBS_TP_OPER = {
    "1": "Fornecimento com pagamento posterior",
    "2": "Recebimento do pagamento com fornecimento já realizado",
    "3": "Fornecimento com pagamento já realizado",
    "4": "Recebimento do pagamento com fornecimento posterior",
    "5": "Fornecimento e recebimento do pagamento concomitantes",
}
"""`IBSCBS/tpOper` — só para operações com entes governamentais ou outros serviços sobre bens
imóveis (`TSRTCTpOper`)."""

IBSCBS_TP_ENTE_GOV = {
    "1": "União",
    "2": "Estado",
    "3": "Distrito Federal",
    "4": "Município",
}

IBSCBS_IND_DEST = {
    "0": "O destinatário é o próprio tomador (tomador = adquirente = destinatário)",
    "1": "O destinatário não é o próprio tomador (outra pessoa ou estabelecimento)",
}
"""`IBSCBS/indDest` — obrigatório sempre que o grupo IBS/CBS é incluído (`TSRTCIndDest`)."""

IBSCBS_TP_AJUSTE_BC_LOC_IMOVEIS = {
    "01": "Tributos inclusos no aluguel (ex.: IPTU) — só NBS 1.1002.10.00 ou 1.1002.20.00",
    "02": "Emolumento incluso no aluguel — só NBS 1.1002.10.00 ou 1.1002.20.00",
    "03": "Condomínio incluso no aluguel — só NBS 1.1002.10.00 ou 1.1002.20.00",
    "04": "Redutor Social (Art. 260, LC 214/2025) — só NBS 1.1002.10.00",
    "99": "Outras parcelas inclusas no aluguel",
}
"""`gAjusteBCLocImoveis/tpAjusteBCLocImoveis` (`TSAjusteBCLocImoveis`) — valores que NÃO entram na
base de cálculo do IBS/CBS de locação de imóveis. O código 04 é o redutor social da locação
residencial (R$ 600/mês por imóvel, Art. 260 da LC 214/2025 com redação da LC 227/2026)."""

NIF_MOTIVOS_IBSCBS = NIF_MOTIVOS
"""`IBSCBS/dest` usa o mesmo `cNaoNIF` (`TSCodNaoNIF`) do tomador — ver `NIF_MOTIVOS`."""

MARCADORES = ("{MES}", "{ANO}")

MESES_PT = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
            "Setembro", "Outubro", "Novembro", "Dezembro")


def _id(prefixo: str) -> str:
    return f"{prefixo}_{uuid.uuid4().hex[:10]}"


def pis_cofins_regra(regime: str) -> str:
    """'proibido' (grupo tribFed inteiro proibido pra MEI, RN 518), 'obrigatorio' (Presumido/Real)
    ou 'opcional' (Simples ME/EPP)."""
    if regime == "mei":
        return "proibido"
    if regime in ("presumido", "real"):
        return "obrigatorio"
    return "opcional"


def issqn_regra(regime: str) -> str:
    """'nao_aplica': pra MEI o grupo valores/trib/tribMun inteiro é proibido (RN 49) — o ISS do MEI é
    o valor fixo do DAS-MEI, não entra por nota. 'aplica': todo o resto."""
    return "nao_aplica" if regime == "mei" else "aplica"


# ------------------------------------------------------------------------------------------- padrões
def pis_cofins_padrao() -> dict:
    return {"incluir": False, "regime": "cumulativo", "cst_pis": "", "cst_cofins": "",
            "aliquota_pis": 0.0, "aliquota_cofins": 0.0, "tp_ret_pis_cofins": 0}


def issqn_padrao() -> dict:
    return {"trib_issqn": 1, "tp_ret_issqn": 1}


def ibscbs_padrao() -> dict:
    """Configuração GERAL de IBS/CBS do PERFIL (Etapa 4.4): `cclasstrib` guarda código + descrição
    juntos, igual a `ctn`/`nbs` acima. Só o que é igual em toda nota deste perfil — classificação
    (cClassTrib/CST), destinatário diferente e se a operação envolve bem imóvel (liga/desliga). Os
    dados que variam por imóvel (município, inscrição, CIB, copropriedade) NÃO ficam aqui — vêm do
    cadastro do tomador (`imovel_padrao()`, cada imóvel é um tomador); valor da operação, ajustes
    da base e bens móveis variam por nota e ficam só no lançamento."""
    return {
        "incluir": False,
        "cclasstrib": "",
        "ind_dest": False, "dest_nome": "", "dest_documento": "",
        "imovel": False,
    }


def imovel_padrao() -> dict:
    """Dados de IBS/CBS do imóvel deste TOMADOR (Etapa 4.4): o que falta além do que já existe em
    `tomador["endereco"]` (`codigo_municipio_ibge` já serve de município do imóvel, cep/logradouro/
    número/complemento/bairro já servem de endereço da unidade imobiliária). Cada imóvel é o
    cadastro de um tomador próprio (ver o caso real que motivou isto: duas casas da mesma pessoa, dois
    cadastros, cada um com seu `perfil_id` e agora também seu `imovel`)."""
    return {"inscricao_imobiliaria": "", "cib": "", "copropriedade": 100.0}


def copiar_ibscbs(origem: dict) -> dict:
    """Cópia independente da configuração de IBS/CBS de outro perfil (botão "Copiar configuração
    de outro perfil" — útil entre perfis parecidos, ex.: locação residencial e não residencial).
    Devolve sempre um dict novo (`deepcopy`); editar o resultado não afeta o perfil de origem."""
    return copy.deepcopy({**ibscbs_padrao(), **(origem or {})})


def perfil_padrao(nome: str = "") -> dict:
    """`ctn` e `nbs` guardam código + descrição juntos, do jeito que o portal mostra no combo
    (ex.: "99.01.01 - Serviços sem a incidência de ISSQN e ICMS"), pra copiar e colar direto.

    `issqn` são os campos oficiais `tribMun/tribISSQN` (1 Tributável, 2 Imunidade, 3 Exportação,
    4 Não incidência) e `tribMun/tpRetISSQN` (1 Não retido, 2 Retido pelo tomador, 3 pelo intermediário).
    """
    return {
        "id": _id("perfil"), "nome": nome, "ativo": True,
        "ctn": "", "nbs": "",
        "issqn": issqn_padrao(),
        "pis_cofins": pis_cofins_padrao(),
        "ibscbs": ibscbs_padrao(),
        "descricao": {"modo": "fixo", "texto": ""},
        "informacoes_complementares": "",
        # Override de `trib/totTrib` (Lei 12.741/2012) por perfil de serviço — pedido do Abner em
        # 22/12/2026: cada perfil/NBS pode ter uma presunção de lucro diferente (ex.: serviços em
        # geral 32%, transporte 16%, revenda 8% — Lei 9.249/1995 art. 15 §1º), então o percentual
        # único por empresa (`percentual_tributos_federais/estaduais/municipais`, ver
        # `configuracao_padrao`) não serve para toda nota da mesma empresa. `None` = herda o padrão
        # da empresa (comportamento de antes desta mudança); só um número confirma o override. Ver
        # `percentuais_tributos_aproximados` para a resolução. NÃO CONFIRMADO em fonte oficial: não
        # há manual da NFS-e Nacional dizendo que o rateio deve ser por perfil — é só a forma mais
        # fiel à Lei 9.249/1995 de refletir presunções diferentes por tipo de serviço.
        "percentual_tributos_federais": None, "percentual_tributos_estaduais": None,
        "percentual_tributos_municipais": None,
    }


def endereco_padrao() -> dict:
    return {"cep": "", "logradouro": "", "numero": "", "complemento": "", "bairro": "", "municipio": "", "uf": "",
            "codigo_municipio_ibge": "",
            # Endereço no exterior (`toma/end/endExt`, E0242) - só usado quando o tomador é
            # identificado por NIF; logradouro/número/complemento/bairro acima são compartilhados
            # com o endereço nacional (TCEndereco, mesmo grupo pros dois).
            "pais": "", "codigo_postal": "", "cidade": "", "estado_provincia": ""}


def endereco_rua_padrao() -> dict:
    """Só a parte de logradouro: usada no endereço do prestador (`cfg["endereco"]`), cujo
    município/UF/código IBGE já ficam direto em `cfg["municipio"]`/`cfg["uf"]`/`cfg["codigo_municipio_ibge"]`
    (não duplica)."""
    return {"cep": "", "logradouro": "", "numero": "", "complemento": "", "bairro": ""}


def tomador_padrao(nome: str = "") -> dict:
    """`modo_identificacao`: "herdar" (usa o padrão da empresa), "documento" (só CPF/CNPJ, endereço vem do
    cadastro) ou "endereco" (a nota precisa do endereço completo, ex.: locação de imóvel). `endereco` só é
    obrigatório preencher quando o modo efetivo for "endereco"; o texto livre dele é só pra ajudar no casamento."""
    return {
        "id": _id("tomador"), "nome": nome, "documento": "",
        "modo_identificacao": "herdar", "endereco": endereco_padrao(), "endereco_livre": "",
        "telefone": "", "email": "",
        "nif": "", "motivo_sem_nif": "",  # tomador estrangeiro sem CPF/CNPJ (raro) — ver NIF_MOTIVOS
        "perfil_id": None,
        "imovel": imovel_padrao(),
        "descricao": {"modo": "herdar", "texto": ""},
        "informacoes_complementares": {"modo": "herdar", "texto": ""},
        "ativo": True,
    }


def configuracao_padrao() -> dict:
    perfil = perfil_padrao("Padrão")
    return {
        "versao": VERSAO_ATUAL,
        "versao_leiaute": "1.01",
        "ambiente": "1",
        "regime": "simples", "regime_especial_tributacao": 0,
        "inscricao_municipal": "", "telefone": "", "email": "",
        # `trib/totTrib` (Lei 12.741/2012, "nota fiscal transparente") só para quem NÃO é optante do
        # Simples Nacional nem MEI - regras E0712/E0713/E0710 proíbem indTotTrib/pTotTribSN pra esse
        # caso (confirmado em produção real, teste em 24/11, dados anonimizados). O padrão federal (11,33%)
        # é a composição usual do Lucro Presumido pra serviços - PIS 0,65% + COFINS 3% + IRPJ
        # 15%×32% (presunção) = 4,80% + CSLL 9%×32% = 2,88% (confirmado pelo Abner contra o valor
        # que o próprio portal mostra na emissão manual) - editável por empresa, porque a presunção
        # muda com o regime/atividade.
        "percentual_tributos_federais": 11.33, "percentual_tributos_estaduais": 0.0,
        "percentual_tributos_municipais": 0.0,
        # Art. 260, LC 214/2025 (redação da LC 227/2026): base R$ 600,00/mês/imóvel, corrigida pelo
        # IPCA desde 16/01/2025 - a lei não traz o valor já atualizado (nem diz quem divulga o
        # número pronto), por isso fica editável aqui (tela "Configurar emissão → Empresa") em vez
        # de fixo no código. Padrão inicial R$ 652,52: ESTIMATIVA NÃO OFICIAL da consultoria, com o
        # IPCA público do IBGE (SIDRA, tabela 1737) acumulado de fev/2025 a nov/2026 (fator ≈
        # 8,75%), decisão do Abner em 22/12/2026 de usar o valor mais próximo da lei em vez do
        # R$ 600,00 nominal, já que o recolhimento efetivo de 2026 ainda não é obrigatório (art.
        # 348, §1º) - ver `.notes/redutor-social-locacao-ferreira-maria-nota97-22-12-2026.md`,
        # seção Adendo. NÃO CONFIRMADO em fonte oficial (falta o IPCA de dez/2026 e um ato do
        # Comitê Gestor do IBS/RFB fixando o valor); usado no ajuste automático "04" das notas de
        # locação residencial.
        "redutor_social_locacao_valor": 652.52,
        "municipio": "", "uf": "", "codigo_municipio_ibge": "",
        "endereco": endereco_rua_padrao(),
        "simples": {"aliquota_mes": 0.0},
        "identificacao_tomador_padrao": "documento",
        "perfis": [perfil],
        "perfil_padrao_id": perfil["id"],
        "tomadores": [],
    }


def percentuais_tributos_aproximados(empresa_emissao: dict, perfil: dict) -> dict:
    """Resolve os 3 percentuais de `trib/totTrib/pTotTrib` (Federal/Estadual/Municipal, Lei
    12.741/2012) para ESTE perfil: usa o override do perfil quando ele tiver um número
    (`perfil["percentual_tributos_federais"/"estaduais"/"municipais"]` não `None`), senão herda o
    padrão da empresa (`empresa_emissao`). Pedido do Abner em 22/12/2026, pra permitir presunções
    diferentes por tipo de serviço na mesma empresa (ver comentário em `perfil_padrao`)."""
    def _resolvido(chave: str) -> float:
        valor_perfil = (perfil or {}).get(chave)
        if valor_perfil is not None:
            return valor_perfil
        return empresa_emissao.get(chave, 0.0) or 0.0
    return {
        "percentual_tributos_federais": _resolvido("percentual_tributos_federais"),
        "percentual_tributos_estaduais": _resolvido("percentual_tributos_estaduais"),
        "percentual_tributos_municipais": _resolvido("percentual_tributos_municipais"),
    }


ROTULOS_TRIBUTOS_APROXIMADOS = {"percentual_tributos_federais": "Federal", "percentual_tributos_estaduais": "Estadual",
                                 "percentual_tributos_municipais": "Municipal"}


def validar_percentual_tributo_aproximado(chave: str, valor: float | None) -> None:
    """Trava 0-100% (igual à alíquota de PIS/COFINS, regra do leiaute E0686/E0692) para os 3 campos
    de `trib/totTrib/pTotTrib` — tanto o padrão da empresa quanto o override por perfil. `None`
    (campo em branco, "herda da empresa") sempre passa. Levanta `ValueError` com mensagem pronta
    pra mostrar na tela. Pedido do Analista em 22/12/2026, na revisão dos tributos por perfil."""
    if valor is not None and not (0 <= valor <= 100):
        raise ValueError(f"Tributo aproximado {ROTULOS_TRIBUTOS_APROXIMADOS[chave]} tem que estar entre 0% e 100%.")


# ------------------------------------------------------------------------------------------- migração
def migrar(bruto: dict | None) -> dict:
    """Preenche o que falta com o padrão e devolve na versão atual. Não apaga campos desconhecidos
    (uma versão futura pode já ter gravado algo que esta não conhece)."""
    cfg = {**configuracao_padrao(), **(bruto or {})}
    if not cfg.get("perfis"):
        p = perfil_padrao("Padrão")
        cfg["perfis"] = [p]
        cfg["perfil_padrao_id"] = p["id"]
    cfg["perfis"] = [{**perfil_padrao(), **p} for p in cfg["perfis"]]
    for p in cfg["perfis"]:
        p["pis_cofins"] = {**pis_cofins_padrao(), **(p.get("pis_cofins") or {})}
        p["issqn"] = {**issqn_padrao(), **(p.get("issqn") or {})}
        p["ibscbs"] = {**ibscbs_padrao(), **(p.get("ibscbs") or {})}
        p["descricao"] = {**{"modo": "fixo", "texto": ""}, **(p.get("descricao") or {})}
    ids_perfis = {p["id"] for p in cfg["perfis"]}
    if cfg.get("perfil_padrao_id") not in ids_perfis:
        cfg["perfil_padrao_id"] = cfg["perfis"][0]["id"]
    cfg["tomadores"] = [{**tomador_padrao(), **t} for t in (cfg.get("tomadores") or [])]
    for t in cfg["tomadores"]:
        t["descricao"] = {**{"modo": "herdar", "texto": ""}, **(t.get("descricao") or {})}
        t["informacoes_complementares"] = {**{"modo": "herdar", "texto": ""}, **(t.get("informacoes_complementares") or {})}
        t["endereco"] = {**endereco_padrao(), **(t.get("endereco") or {})}
        t["imovel"] = {**imovel_padrao(), **(t.get("imovel") or {})}
        if t.get("modo_identificacao") not in ("herdar", *MODOS_IDENTIFICACAO):
            t["modo_identificacao"] = "herdar"
        if t.get("perfil_id") not in ids_perfis:
            t["perfil_id"] = None
    cfg["endereco"] = {**endereco_rua_padrao(), **(cfg.get("endereco") or {})}
    cfg["simples"] = {**{"aliquota_mes": 0.0}, **(cfg.get("simples") or {})}
    if cfg.get("identificacao_tomador_padrao") not in MODOS_IDENTIFICACAO:
        cfg["identificacao_tomador_padrao"] = "documento"
    if cfg.get("versao_leiaute") not in ("1.01", "1.02"):
        cfg["versao_leiaute"] = "1.01"
    if cfg.get("ambiente") not in AMBIENTES:
        cfg["ambiente"] = "1"
    cfg["versao"] = VERSAO_ATUAL
    return cfg


def versao_leiaute_por_ambiente(ambiente: str) -> str:
    """Par host/leiaute escolhido junto (Etapa 5.2): Ambiente 1 -> `"1.01"`, Ambiente 2 ->
    `"1.02"`. Usado pela tela de configuração para nunca deixar os dois campos dessincronizados
    quando o Abner troca o ambiente de uma empresa."""
    return "1.02" if ambiente == "2" else "1.01"


# ------------------------------------------------------------------------------------------- validação
def perfil_completo(perfil: dict) -> bool:
    return bool(perfil.get("ctn") and perfil.get("nbs"))


def configuracao_completa(cfg: dict) -> bool:
    """Já tem o mínimo para tentar uma emissão: regime, município, endereço do prestador
    e pelo menos um perfil ativo e completo. A Inscrição Municipal (`prest/IM`) é opcional no
    XSD oficial (`minOccurs="0"`, RN 201: só é exigida de quem tem cadastro complementar no CNC
    do município) — não entra na validação. O grupo `prest/end` também é opcional no leiaute
    (`minOccurs="0"`, confirmado pela thread do motor de emissão) — exigir o endereço aqui é
    uma decisão própria do ADGE (a nota fica mais completa), não uma obrigação do leiaute."""
    if not cfg or cfg.get("regime") not in REGIMES:
        return False
    if not cfg.get("municipio"):
        return False
    if not cfg.get("endereco", {}).get("logradouro"):
        return False
    ativos = [p for p in cfg.get("perfis", []) if p.get("ativo")]
    return any(perfil_completo(p) for p in ativos)


def perfil_por_id(cfg: dict, perfil_id: str) -> dict | None:
    return next((p for p in cfg.get("perfis", []) if p["id"] == perfil_id), None)


def perfil_efetivo(cfg: dict, tomador: dict | None) -> dict | None:
    """O perfil que vale para um tomador: o dele, se tiver; senão o perfil padrão da empresa."""
    if tomador and tomador.get("perfil_id"):
        p = perfil_por_id(cfg, tomador["perfil_id"])
        if p:
            return p
    return perfil_por_id(cfg, cfg.get("perfil_padrao_id"))


def aplicar_ibscbs_padrao(lanc, perfil: dict | None) -> None:
    """Preenche os campos GERAIS de IBS/CBS (`cclasstrib`/`cst`, destinatário diferente) de um
    `Lancamento` a partir do perfil (`perfil["ibscbs"]`), só quando o lançamento ainda não tiver
    NADA preenchido nesses campos — hoje é o caso de lançamentos vindos de planilha ou de documento
    do cliente (não têm etapa de IBS/CBS); nunca sobrescreve uma escolha já feita no lançamento
    manual ou numa chamada anterior desta função. Os dados do IMÓVEL (quando a operação envolve bem
    imóvel) não vêm daqui — ver `aplicar_imovel_do_tomador`, que usa o cadastro do tomador casado."""
    ib = (perfil or {}).get("ibscbs") or {}
    if not ib.get("incluir"):
        return
    if lanc.incluir_ibscbs or lanc.ibscbs_cclasstrib or lanc.ibscbs_c_ind_op:
        return
    reg = do.cclasstrib_por_texto_formatado(ib.get("cclasstrib", ""))
    if not reg:
        return
    lanc.incluir_ibscbs = True
    lanc.ibscbs_cclasstrib = reg["cclasstrib"]
    lanc.ibscbs_cst = reg["cst"]
    if ib.get("ind_dest"):
        lanc.ibscbs_ind_dest = "1"
        lanc.ibscbs_dest_nome = ib.get("dest_nome", "")
        lanc.ibscbs_dest_documento = ib.get("dest_documento", "")
    if ib.get("imovel"):
        # Mesmo código fixo que a etapa manual usa pra esta operação — ver o comentário equivalente
        # em `emissao_ui.py:_coletar_campos_ibscbs`. NÃO CONFIRMADO em fonte oficial (Anexo
        # ANEXO_C-INDOP): indicador 020101 fixo no código, sem confirmação para locação residencial.
        lanc.ibscbs_c_ind_op = "020101"
        if not lanc.ibscbs_imovel_vtotoper:
            # `vTotOper` (XSD `TCRTCLocacaoImovel`, "valor total da operação... associado ao
            # aluguel, renda ou equivalente") é o próprio valor da nota - nunca um campo digitado à
            # parte (pedido do Abner em 22/12/2026, depois de um E0937 real (dados anonimizados):
            # faltava esse campo porque nada preenchia). Só entra quando ainda não tiver nada (não
            # sobrescreve edição manual feita antes de chamar esta função).
            lanc.ibscbs_imovel_vtotoper = lanc.valor


def aplicar_imovel_do_tomador(lanc, tomador: dict | None) -> None:
    """Preenche os dados do IMÓVEL de um `Lancamento` (município, inscrição imobiliária, CIB,
    copropriedade, endereço da unidade) a partir do CADASTRO DO TOMADOR casado (Etapa 4.4) — cada
    imóvel é o cadastro de um tomador próprio, com seu `endereco` (município já vem dali, em
    `codigo_municipio_ibge`) e seu `imovel` (`inscricao_imobiliaria`/`cib`/`copropriedade`). Só age
    quando a operação já foi marcada como envolvendo bem imóvel (`lanc.ibscbs_c_ind_op`, setado por
    `aplicar_ibscbs_padrao` ou na tela manual) e o lançamento ainda não tiver nada preenchido nesses
    campos — nunca sobrescreve edição manual. Valor da operação e ajustes continuam só por nota."""
    if not lanc.ibscbs_c_ind_op or not tomador:
        return
    if lanc.ibscbs_imovel_cmun or lanc.ibscbs_unidades_imobiliarias:
        return
    end = tomador.get("endereco") or {}
    im = tomador.get("imovel") or {}
    lanc.ibscbs_imovel_cmun = end.get("codigo_municipio_ibge", "")
    lanc.ibscbs_imovel_pcopropriedade = im.get("copropriedade", 100.0)
    lanc.ibscbs_unidades_imobiliarias = [{
        "inscimobfisc": im.get("inscricao_imobiliaria", ""), "cib": im.get("cib", ""),
        "endereco": {"cep": end.get("cep", ""), "logradouro": end.get("logradouro", ""),
                     "numero": end.get("numero", ""), "complemento": end.get("complemento", ""),
                     "bairro": end.get("bairro", "")},
        "ajustes": [],
    }]


# ------------------------------------------------------------------------------------------- texto
def aplicar_marcadores(texto: str, mes: int, ano: int) -> str:
    """Troca {MES} (nome do mês, ex. 'Outubro') e {ANO} pela competência informada."""
    if not texto:
        return texto
    nome_mes = MESES_PT[mes - 1] if 1 <= mes <= 12 else ""
    return texto.replace("{MES}", nome_mes).replace("{ANO}", str(ano))


def descricao_efetiva(perfil: dict, tomador: dict | None, mes: int, ano: int) -> str:
    """Resolve a descrição final: tomador (se não for 'herdar') tem prioridade sobre a do perfil."""
    bloco = (tomador or {}).get("descricao", {"modo": "herdar"})
    if bloco.get("modo") == "herdar" or not tomador:
        bloco = perfil.get("descricao", {})
    texto = bloco.get("texto", "")
    return aplicar_marcadores(texto, mes, ano) if bloco.get("modo") in ("mes_ano",) else texto


def informacoes_complementares_efetivas(perfil: dict, tomador: dict | None) -> str:
    bloco = (tomador or {}).get("informacoes_complementares", {"modo": "herdar"})
    if bloco.get("modo") == "herdar" or not tomador:
        return perfil.get("informacoes_complementares", "")
    return bloco.get("texto", "")


# ------------------------------------------------------------------------------------------- identificação/endereço
def modo_identificacao_efetivo(cfg: dict, tomador: dict) -> str:
    """"documento" ou "endereco": o modo do tomador, ou o padrão da empresa quando ele estiver em "herdar"."""
    modo = tomador.get("modo_identificacao", "herdar")
    return modo if modo in MODOS_IDENTIFICACAO else cfg.get("identificacao_tomador_padrao", "documento")


def endereco_completo(tomador: dict) -> str:
    """Endereço do tomador como uma linha só, pra exibir na tela e pra casar com o texto do lançamento."""
    e = tomador.get("endereco") or {}
    partes = [e.get("logradouro", ""), e.get("numero", ""), e.get("complemento", ""), e.get("bairro", ""),
              e.get("municipio", ""), e.get("uf", ""), e.get("cep", "")]
    partes = [p for p in partes if p]
    livre = tomador.get("endereco_livre", "")
    return ", ".join(partes) if partes else livre


# ------------------------------------------------------------------------------------------- casamento de tomador
def _normalizar(texto: str) -> str:
    return " ".join((texto or "").upper().split())


_RE_PREFIXO_NUMERO = re.compile(r"\bN[ºO°]\.?\b|\bNUMERO\b")


def _normalizar_endereco(texto: str) -> str:
    """Normalização mais forte que `_normalizar`, só pra casar endereço/imóvel (Etapa 4.4): tira
    também vírgula, traço e abreviações de "número" ("nº", "n°", "numero") — documentos de meses
    diferentes do mesmo cliente variam nessa pontuação sem mudar de imóvel (ex.: "nº 85, A - Frente"
    num mês, "nº 85 - A - Frente" no mês seguinte). Mantém letras/números, inclusive o complemento
    ("A", "B", "Fundo", "Casa 2"), que é o que de fato separa um imóvel do outro na mesma rua/número."""
    t = _normalizar(texto)
    t = _RE_PREFIXO_NUMERO.sub(" ", t)
    t = re.sub(r"[,\-–—.]", " ", t)
    return " ".join(t.split())


def _normalizar_documento(doc: str) -> str:
    return "".join(c for c in (doc or "") if c.isdigit())


def chave_imovel_unidade(unidade: dict) -> str:
    """Chave estável para reconhecer o MESMO imóvel entre lançamentos/notas diferentes (usada pelo
    rateio do redutor social por imóvel/mês — ver `dps._aplicar_redutor_social` e
    `historico.redutor_abatido_por_imovel`). Prioridade: CIB (Cadastro Imobiliário Brasileiro) >
    inscrição imobiliária fiscal > endereço normalizado (mesma normalização forte do casamento de
    tomador, `_normalizar_endereco`, que já tira pontuação que varia de mês a mês sem mudar de
    imóvel, mas preserva o complemento). Devolve "" quando não há dado suficiente para identificar
    o imóvel — nesse caso a unidade fica fora do rateio (recebe sempre o valor cheio, igual ao
    comportamento de antes desta mudança, nunca acumula nem consome cota de ninguém)."""
    cib = (unidade.get("cib") or "").strip()
    if cib:
        return f"cib:{cib.upper()}"
    insc = (unidade.get("inscimobfisc") or "").strip()
    if insc:
        return f"insc:{_normalizar_endereco(insc)}"
    end = unidade.get("endereco") or {}
    texto = " ".join(str(end.get(c) or "") for c in ("logradouro", "numero", "complemento", "bairro"))
    normalizado = _normalizar_endereco(texto)
    return f"end:{normalizado}" if normalizado else ""


def _desempatar_tomadores(candidatos: list, nome: str, endereco: str, perfil_nome: str, cfg: dict) -> dict | None:
    """Mais de um tomador ativo com o mesmo documento (ex.: duas casas da mesma pessoa, cada uma
    com seu perfil — ver o caso real que motivou isto): tenta desempatar primeiro pelo nome exato do lançamento
    (cada cadastro normalmente tem um nome diferente, tipo "Maria - Casa" vs "Maria - Salão"),
    depois pelo endereço (normalização forte — útil quando o nome bruto do documento do cliente é
    igual nos dois lançamentos, ex.: duas linhas de "Maria da Silva Exemplo" com o mesmo CPF, só o
    endereço difere), depois pelo nome do perfil (quando o lançamento já veio com um perfil
    explícito, ex.: coluna da planilha). Sem conseguir desempatar com certeza, devolve None — fica
    ambíguo de propósito, pra não arriscar aplicar o perfil/imóvel errado; o usuário escolhe na tela
    (fica como "Precisa de perfil")."""
    nome_n = _normalizar(nome)
    if nome_n:
        por_nome = [t for t in candidatos if _normalizar(t.get("nome")) == nome_n]
        if len(por_nome) == 1:
            return por_nome[0]
        if por_nome:
            candidatos = por_nome
    end_n = _normalizar_endereco(endereco)
    if end_n:
        por_endereco = [t for t in candidatos if _normalizar_endereco(endereco_completo(t)) == end_n]
        if len(por_endereco) == 1:
            return por_endereco[0]
        if por_endereco:
            candidatos = por_endereco
    if perfil_nome:
        perfil_n = _normalizar(perfil_nome)
        id_por_nome_perfil = {_normalizar(p.get("nome", "")): p["id"] for p in cfg.get("perfis", [])}
        perfil_id = id_por_nome_perfil.get(perfil_n)
        if perfil_id:
            por_perfil = [t for t in candidatos if t.get("perfil_id") == perfil_id]
            if len(por_perfil) == 1:
                return por_perfil[0]
    return None


def encontrar_tomador(cfg: dict, documento: str = "", nome: str = "", endereco: str = "", perfil_nome: str = "") -> dict | None:
    """Casa um lançamento com um tomador recorrente já cadastrado. Prioridade: documento exato,
    depois nome normalizado, depois endereço (normalização forte — ver `_normalizar_endereco`, tira
    pontuação que varia de mês a mês sem mudar o imóvel, mas preserva o complemento). Campo em
    branco no cadastro não entra no casamento por esse critério. Só considera tomadores ativos.
    Dois (ou mais) tomadores ativos com o mesmo documento: tenta desempatar por nome/endereço/perfil
    (`_desempatar_tomadores`); não conseguindo, devolve None em vez de escolher um dos dois
    arbitrariamente — mesma regra pro endereço sozinho (sem documento batendo): dois ou mais
    cadastros batendo igual também devolve None, nunca escolhe o primeiro à toa."""
    ativos = [t for t in cfg.get("tomadores", []) if t.get("ativo", True)]
    doc = _normalizar_documento(documento)
    if doc:
        candidatos = [t for t in ativos if _normalizar_documento(t.get("documento")) == doc]
        if len(candidatos) == 1:
            return candidatos[0]
        if len(candidatos) > 1:
            return _desempatar_tomadores(candidatos, nome, endereco, perfil_nome, cfg)
    nome_n = _normalizar(nome)
    if nome_n:
        for t in ativos:
            if _normalizar(t.get("nome")) == nome_n:
                return t
    end_n = _normalizar_endereco(endereco)
    if end_n:
        candidatos = [t for t in ativos if _normalizar_endereco(endereco_completo(t)) == end_n]
        if len(candidatos) == 1:
            return candidatos[0]
    return None


def tomadores_com_endereco_duplicado(cfg: dict) -> set:
    """IDs dos tomadores ATIVOS cujo endereço (normalização forte) é igual ao de outro tomador
    ativo — provável cadastro duplicado (Etapa 4.4: dois cadastros pro mesmo imóvel atrapalham o
    casamento por endereço). Usado pela tela de Tomadores recorrentes pra avisar antes de rodar
    qualquer prévia; endereço em branco não entra (nada pra duplicar)."""
    ativos = [t for t in cfg.get("tomadores", []) if t.get("ativo", True)]
    por_endereco: dict[str, list] = {}
    for t in ativos:
        chave = _normalizar_endereco(endereco_completo(t))
        if chave:
            por_endereco.setdefault(chave, []).append(t["id"])
    duplicados: set = set()
    for ids in por_endereco.values():
        if len(ids) > 1:
            duplicados.update(ids)
    return duplicados
