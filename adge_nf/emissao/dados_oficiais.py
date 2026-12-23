"""Dados oficiais para validação de CTN/NBS na tela de emissão (V2.0).

Fontes (lidas pela thread de pesquisa, 19/11/2026, não de memória):

- `dados/ctn_lista.json`: lista COMPLETA e oficial dos 338 CTN do Anexo B vigente
  (`anexo_b-nbs2-lista_servico_nacional-snnfse-v1-01-20260122.xlsx`). Usada para a busca de CTN
  e para `aviso_ctn_fora_da_tabela`: um código fora desta lista (regra de negócio E0310 do
  leiaute oficial) só gera AVISO desde 22/12/2026 (pedido do Abner) — nunca bloqueia salvar
  nem emitir; quem decide se o código é aceito é a Sefin Nacional.

- `dados/nbs_sugestoes.json`: códigos-folha (padrão X.XXXX.XX.XX) do Anexo B NBS2 v1.01
  (`anexo_b-nbs2-lista_servico_nacional-snnfse-v1-01-20260122.xlsx`, aba `LISTA.NBS_v2.0`,
  Etapa 4.3) — cobertura bem mais ampla que antes (917 dos 918 códigos-folha da planilha;
  só fica de fora o código genérico "9.9999.99.99", sem descrição na própria planilha). Mesmo
  assim serve só de sugestão para a busca, nunca para bloquear "NBS inexistente" — o leiaute
  nacional não tem regra de negócio de NBS existente/inexistente como tem pro CTN (E0310).

- `dados/alerta_regime_simples.json`: por item.subitem da LC 116 (4 dígitos), quais
  códigos de atividade do Simples Nacional (`cod_ativ_sn`, do Anexo VIII) costumam
  aparecer associados a ele — ex. "9" = Anexo III/V, "IMP" = atividade impeditiva ao
  Simples Nacional. A própria Receita Federal diz, na página oficial do Anexo VIII, que
  ele "NÃO HÁ REGRAS DE NEGÓCIO BASEADAS NESTE ANEXO NO AMBIENTE DO PILOTO RTC
  (PRODUÇÃO RESTRITA) NEM EM PRODUÇÃO" — então isso é só um ALERTA próprio do ADGE NF
  Downloader (apoiado numa tabela de referência da Receita), nunca uma rejeição do
  leiaute nacional.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

_PASTA_DADOS = Path(__file__).resolve().parent / "dados"


def _normalizar_busca(texto: str) -> str:
    """Minúsculas e sem acento, pra buscar "analise" e achar "análise"."""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in sem_acento if not unicodedata.combining(c)).lower()


def _normalizar_codigo(texto: str) -> str:
    """Só letras e números, pra buscar "990101" e achar "99.01.01" (ou "110021000" e achar
    "1.1002.10.00") — a pontuação do código não importa pra quem está digitando."""
    return re.sub(r"[^0-9a-z]", "", _normalizar_busca(texto))


@lru_cache(maxsize=1)
def _ctn_lista() -> list[dict]:
    with open(_PASTA_DADOS / "ctn_lista.json", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _ctn_por_codigo() -> dict[str, dict]:
    return {r["cTribNac"]: r for r in _ctn_lista()}


@lru_cache(maxsize=1)
def _nbs_sugestoes() -> list[dict]:
    with open(_PASTA_DADOS / "nbs_sugestoes.json", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _alerta_regime() -> dict[str, list[dict]]:
    with open(_PASTA_DADOS / "alerta_regime_simples.json", encoding="utf-8") as f:
        return json.load(f)


def _so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def formatar_ctn(registro: dict) -> str:
    return f"{registro['codigo']} - {registro['descricao']}"


def listar_ctn() -> list[str]:
    """Todas as opções de CTN formatadas "código - descrição", na ordem oficial."""
    return [formatar_ctn(r) for r in _ctn_lista()]


def buscar_ctn(texto: str, limite: int = 30) -> list[str]:
    """Filtra CTN por código (com ou sem pontuação: "990101" acha "99.01.01") ou por palavra na
    descrição (busca tipo o portal, sem acento)."""
    alvo = _normalizar_busca(texto)
    alvo_codigo = _normalizar_codigo(texto)
    if not alvo:
        return listar_ctn()[:limite]
    achados = [
        formatar_ctn(r) for r in _ctn_lista()
        if alvo in _normalizar_busca(r["descricao"])
        or (alvo_codigo and alvo_codigo in _normalizar_codigo(r["codigo"]))
    ]
    return achados[:limite]


def extrair_codigo_ctn(texto_formatado: str) -> str:
    """Tira o código ("99.01.01") do início do texto "código - descrição"."""
    return (texto_formatado or "").split(" - ", 1)[0].strip()


def ctn_existe(texto_ou_codigo: str) -> bool:
    """True se o CTN (código "99.01.01" ou os 6 dígitos) está na lista oficial do Anexo B.
    Texto vazio não é considerado erro de existência (é tratado como campo não preenchido)."""
    codigo = extrair_codigo_ctn(texto_ou_codigo)
    if not codigo:
        return True
    return _so_digitos(codigo) in _ctn_por_codigo()


def aviso_ctn_fora_da_tabela(texto_ou_codigo: str) -> str:
    """Aviso (nunca bloqueio — pedido do Abner em 22/12/2026, depois de conferir no portal que um
    CTN que ele queria usar ainda não tinha trabalho vinculado ali) pra quando o código digitado
    não está na tabela local (`ctn_existe`): quem decide se o código é aceito é a Sefin Nacional,
    não este sistema; o aviso só existe pra uma digitação errada não passar despercebida. Devolve
    "" quando o código está na tabela, ou o campo está vazio."""
    if ctn_existe(texto_ou_codigo):
        return ""
    return ("Código não encontrado na tabela que o sistema usa (Anexo B v1.01). Confira se não foi "
            "digitação errada — ainda assim dá pra salvar e emitir; quem decide se o código é aceito "
            "é a Sefin Nacional, não este aviso.")


def aviso_imovel_exige_ctn_9903(texto_ou_codigo_ctn: str, imovel_ligado: bool) -> str:
    """Aviso (nunca bloqueio) pra quando "Operação com bem imóvel" está ligada no perfil mas o CTN
    não é do subitem 99.03 (Locação/cessão/arrendamento de bens imóveis). Baseado numa rejeição REAL
    da Sefin (E0937 "Grupo gLocacao deve ser informado", CTN 99.03.01, 22/12/2026) e num repasse do
    coordenador mapeando E0936/E0937 ("gLocacao obrigatório só com cTribNac do subitem 99.03 e
    proibido nos demais") — NÃO CONFIRMADO no texto oficial do Anexo I nesta sessão (não achei a aba
    "RN DPS_NFS-e 1.02" nos arquivos deste projeto que acesso). Por isso `_montar_ibscbs` (dps.py) só
    monta `gLocacao` quando o CTN começa com "9903"; este aviso é só pra avisar ANTES de emitir que
    um CTN fora de 99.03 com o imóvel ligado não vai gerar o grupo. Devolve "" quando não se aplica."""
    if not imovel_ligado:
        return ""
    codigo = _so_digitos(extrair_codigo_ctn(texto_ou_codigo_ctn))
    if not codigo or codigo.startswith("9903"):
        return ""
    return ("Este perfil está com \"Operação com bem imóvel\" ligado, mas o CTN não é do subitem "
            "99.03 (locação/cessão/arrendamento de imóvel). Pelo repasse mais recente (NÃO CONFIRMADO "
            "no texto oficial do Anexo I ainda), o grupo gLocacao só é aceito com CTN 99.03 — fora "
            "disso o sistema não monta esse grupo na nota. Confira se é mesmo o CTN certo.")


def formatar_nbs(registro: dict) -> str:
    return f"{registro['nbs']} - {registro['descricao']}"


def buscar_nbs(texto: str, limite: int = 30) -> list[str]:
    """Sugestões de NBS (lista do Anexo VIII, não é a tabela oficial completa de NBS). Código
    aceito com ou sem pontuação: "110021000" acha "1.1002.10.00"."""
    alvo = _normalizar_busca(texto)
    alvo_codigo = _normalizar_codigo(texto)
    base = _nbs_sugestoes()
    if alvo:
        base = [r for r in base if alvo in _normalizar_busca(r["descricao"])
                or (alvo_codigo and alvo_codigo in _normalizar_codigo(r["nbs"]))]
    return [formatar_nbs(r) for r in base[:limite]]


@lru_cache(maxsize=1)
def _municipios() -> list[dict]:
    """Tabela oficial dos 5.571 municípios do IBGE (nome, UF e código de 7 dígitos), baixada da
    API `servicodados.ibge.gov.br/api/v1/localidades/municipios` em 19/11/2026 — embutida porque
    o código IBGE do município é obrigatório na DPS (`prest/end/cMun`, `toma/end/cMun`) e não dá
    pra pedir pro usuário decorar ou procurar fora do app."""
    with open(_PASTA_DADOS / "municipios_ibge.json", encoding="utf-8") as f:
        return json.load(f)


def formatar_municipio(registro: dict) -> str:
    return f"{registro['municipio']} - {registro['uf']}"


def buscar_municipio(texto: str, limite: int = 30) -> list[str]:
    """Município por nome (sem acento/pontuação) ou pelo próprio código IBGE de 7 dígitos.
    Texto vazio não devolve a lista inteira (5.571 municípios não cabem num combo) — só depois
    de digitar algo."""
    alvo = _normalizar_busca(texto)
    if not alvo:
        return []
    alvo_codigo = _normalizar_codigo(texto)
    achados = [
        formatar_municipio(r) for r in _municipios()
        if alvo in _normalizar_busca(f"{r['municipio']} {r['uf']}")
        or (len(alvo_codigo) >= 4 and alvo_codigo in r["codigo_ibge"])
    ]
    return achados[:limite]


def municipio_por_texto_formatado(texto_formatado: str) -> dict | None:
    """Acha o registro (município, UF, código IBGE) a partir do texto "Município - UF" que
    o combo de busca devolve. None se não bater com nenhum (texto digitado à mão, por exemplo)."""
    alvo = _normalizar_busca(texto_formatado or "")
    for r in _municipios():
        if _normalizar_busca(formatar_municipio(r)) == alvo:
            return r
    return None


@lru_cache(maxsize=1)
def _moedas() -> list[dict]:
    """Tabela oficial ISO 4217 (código alfabético, código numérico de 3 dígitos e nome), baixada
    em 19/11/2026 de `cdn.jsdelivr.net/npm/currency-codes` (fonte: iso-4217-list-one.xml, publicação
    2024-06-25 do site oficial do ISO 4217) — é o código numérico que `serv/comExt/tpMoeda` exige
    (confirmado: USD=840, EUR=978, BRL=986, não é a tabela de câmbio do Banco Central)."""
    with open(_PASTA_DADOS / "moedas_iso4217.json", encoding="utf-8") as f:
        return json.load(f)


_NOMES_MOEDA_PT = {
    "USD": "Dólar americano", "EUR": "Euro", "GBP": "Libra esterlina", "JPY": "Iene",
    "ARS": "Peso argentino", "CAD": "Dólar canadense", "AUD": "Dólar australiano",
    "CHF": "Franco suíço", "CNY": "Yuan chinês", "MXN": "Peso mexicano", "UYU": "Peso uruguaio",
    "PYG": "Guarani paraguaio", "CLP": "Peso chileno", "BOB": "Boliviano", "BRL": "Real",
    "NZD": "Dólar neozelandês",
}


def formatar_moeda(registro: dict) -> str:
    nome_pt = _NOMES_MOEDA_PT.get(registro["codigo_iso"])
    nome = f"{nome_pt} ({registro['codigo_iso']})" if nome_pt else f"{registro['nome']} ({registro['codigo_iso']})"
    return f"{registro['codigo_numerico']} - {nome}"


def buscar_moeda(texto: str, limite: int = 30) -> list[str]:
    """Moeda por nome em português (quando traduzido) ou inglês, pelo código ISO de letras (ex.
    "USD") ou pelo código numérico (ex. "840") — o que vai de fato na nota é o numérico."""
    alvo = _normalizar_busca(texto)
    if not alvo:
        return []
    achados = [
        r for r in _moedas()
        if alvo in _normalizar_busca(_NOMES_MOEDA_PT.get(r["codigo_iso"], ""))
        or alvo in _normalizar_busca(r["nome"])
        or alvo in _normalizar_busca(r["codigo_iso"])
        or alvo in r["codigo_numerico"]
    ]
    return [formatar_moeda(r) for r in achados[:limite]]


def moeda_por_texto_formatado(texto_formatado: str) -> dict | None:
    """Acha o registro a partir do texto "código - nome (ISO)" que o combo de busca devolve."""
    alvo = _normalizar_busca(texto_formatado or "")
    for r in _moedas():
        if _normalizar_busca(formatar_moeda(r)) == alvo:
            return r
    return None


# --------------------------------------------------------------------------------------- IBS/CBS
@lru_cache(maxsize=1)
def _cclasstrib_lista() -> list[dict]:
    """Catálogo oficial de cClassTrib/CST do IBS/CBS (`cclasstrib.xlsx`, aba "cClass 2026-09-01",
    baixado de nfe.fazenda.gov.br em 20/11/2026) — 173 códigos, com CST, percentuais de redução
    (pRedIBS/pRedCBS) e a citação legal (LC Redação/Link) de cada um."""
    with open(_PASTA_DADOS / "cclasstrib.json", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _cclasstrib_por_codigo() -> dict[str, dict]:
    return {r["cclasstrib"]: r for r in _cclasstrib_lista()}


@lru_cache(maxsize=1)
def _cst_ibscbs_lista() -> list[dict]:
    """Lista oficial fechada de CST do IBS/CBS (aba "CST 2026-09-01" da mesma planilha)."""
    with open(_PASTA_DADOS / "cst_ibscbs.json", encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=1)
def _anexo_viii_nbs() -> dict[str, dict]:
    """Sugestão de cClassTrib por NBS (Anexo VIII, correlação Item×NBS×cClassTrib da Receita
    Federal) — a própria Receita publica esse anexo como "trabalho inicial, ainda em
    desenvolvimento... NÃO HÁ REGRAS DE NEGÓCIO". Serve só de SUGESTÃO editável, nunca trava nada.

    `dados/anexo_viii_nbs_cclasstrib.json` regenerado em 22/12/2026 a partir do CSV completo
    (`correlacao-item-nbs-cclasstrib.csv`) do Anexo VIII v01.02.00 (26/10/2026, enviado pelo
    Abner): 731 NBS distintos no anexo, dos quais 311 têm pelo menos uma sugestão de cClassTrib
    (cclasstrib em branco na linha = sem sugestão pra aquela combinação item×NBS — essas linhas
    são ignoradas). Veio deste arquivo: 50 NBS novos (incluindo 1.1002.10.00/1.1002.20.00 —
    locação de imóveis, cClassTrib 200027 — que antes só vinham do complemento manual abaixo,
    ver `_SUGESTAO_MANUAL_CCLASSTRIB`), 5 que saíram (sem mais sugestão oficial na versão nova)
    e 146 com a lista de sugestões alterada em relação à versão anterior do arquivo. Pra cada NBS,
    as sugestões vêm deduplicadas por (cclasstrib, indop) na ordem em que aparecem no CSV."""
    with open(_PASTA_DADOS / "anexo_viii_nbs_cclasstrib.json", encoding="utf-8") as f:
        return {r["nbs"]: r for r in json.load(f)}


def formatar_cclasstrib(registro: dict) -> str:
    return f"{registro['cclasstrib']} - {registro['nome']}"


def listar_cclasstrib() -> list[str]:
    return [formatar_cclasstrib(r) for r in _cclasstrib_lista()]


def buscar_cclasstrib(texto: str, limite: int = 30) -> list[str]:
    """Busca cClassTrib por código (com/sem pontuação) ou palavra do nome/descrição."""
    alvo = _normalizar_busca(texto)
    alvo_codigo = _normalizar_codigo(texto)
    if not alvo:
        return listar_cclasstrib()[:limite]
    achados = [
        formatar_cclasstrib(r) for r in _cclasstrib_lista()
        if alvo in _normalizar_busca(r["nome"]) or alvo in _normalizar_busca(r["descricao"])
        or (alvo_codigo and alvo_codigo in _normalizar_codigo(r["cclasstrib"]))
    ]
    return achados[:limite]


def cclasstrib_por_texto_formatado(texto_formatado: str) -> dict | None:
    codigo = (texto_formatado or "").split(" - ", 1)[0].strip()
    return _cclasstrib_por_codigo().get(_so_digitos(codigo))


def cst_por_cclasstrib(cclasstrib: str) -> str:
    """O CST que acompanha oficialmente este cClassTrib (cada cClassTrib tem um único CST)."""
    r = _cclasstrib_por_codigo().get(_so_digitos(cclasstrib))
    return r["cst"] if r else ""


def info_legal_cclasstrib(cclasstrib: str) -> dict:
    """{descricao, lc_redacao, link_lei, p_red_ibs, p_red_cbs} para mostrar a base legal e o
    percentual de redução oficial deste cClassTrib na tela — "" / None quando não há."""
    r = _cclasstrib_por_codigo().get(_so_digitos(cclasstrib))
    if not r:
        return {}
    return {"descricao": r["descricao"], "lc_redacao": r["lc_redacao"], "link_lei": r["link_lei"],
            "p_red_ibs": r["p_red_ibs"], "p_red_cbs": r["p_red_cbs"]}


def listar_cst_ibscbs() -> list[str]:
    return [f"{r['cst']} - {r['descricao']}" for r in _cst_ibscbs_lista()]


def sugerir_cclasstrib_por_nbs(nbs_formatado: str) -> list[str]:
    """Sugestão de cClassTrib a partir do NBS do perfil de serviço (Anexo VIII da Receita,
    referência NÃO oficial — sempre editável, nunca bloqueia). "" quando o NBS não está no Anexo
    VIII nem no complemento manual abaixo (o Anexo VIII só cobre um subconjunto dos NBS existentes)."""
    nbs = (nbs_formatado or "").split(" - ", 1)[0].strip()
    item = _anexo_viii_nbs().get(nbs)
    if item:
        return [formatar_cclasstrib(_cclasstrib_por_codigo()[s["cclasstrib"]]) for s in item["sugestoes"]
                if s["cclasstrib"] in _cclasstrib_por_codigo()]
    extra = _SUGESTAO_MANUAL_CCLASSTRIB.get(nbs)
    if extra and extra in _cclasstrib_por_codigo():
        return [formatar_cclasstrib(_cclasstrib_por_codigo()[extra])]
    return []


_SUGESTAO_MANUAL_CCLASSTRIB = {
    # Locação, cessão onerosa e arrendamento de bens imóveis (NBS 1.1002.10.00 residencial e
    # 1.1002.20.00 não residencial) — cClassTrib 200027 confirmado direto na tabela oficial
    # cClassTrib/CST (`cst_descricao` "Alíquota reduzida em 70%", `lc_redacao` citando literalmente
    # o Art. 261, parágrafo único, da LC 214/2025: "As alíquotas do IBS e da CBS relativas às
    # operações de locação, cessão onerosa e arrendamento de bens imóveis ficam reduzidas em 70%").
    # Complementar ao redutor social do Art. 260 (`gAjusteBCLocImoveis/tpAjusteBCLocImoveis=04`,
    # só para a residencial) — os dois mecanismos coexistem na mesma nota, não são alternativos.
    #
    # Até 22/12/2026 este par não aparecia no Anexo VIII extraído (rascunho incompleto da Receita)
    # e só vinha daqui. O Anexo VIII v01.02.00 (26/10/2026) já traz os dois com o mesmo cClassTrib
    # 200027 — ver `_anexo_viii_nbs` — então `sugerir_cclasstrib_por_nbs` já acha pela fonte oficial
    # antes de chegar aqui; mantido mesmo assim como reforço, caso uma regeneração futura do JSON
    # volte a não cobrir algum dos dois.
    "1.1002.10.00": "200027",
    "1.1002.20.00": "200027",
}


@lru_cache(maxsize=1)
def _indop_lista() -> list[dict]:
    """Tabela oficial do código indicador de operação (ANEXO_C-INDOP_IBSCBS, baixado de
    gov.br/nfse em 20/11/2026) — usada só como referência de busca para `IBSCBS/cIndOp`
    (6 dígitos), nunca bloqueia (a lista pode não cobrir todo caso de uso)."""
    with open(_PASTA_DADOS / "indop_ibscbs.json", encoding="utf-8") as f:
        return json.load(f)


def formatar_indop(registro: dict) -> str:
    return f"{registro['codigo']} - {registro['caracteristica']}"


def buscar_indop(texto: str, limite: int = 20) -> list[str]:
    alvo = _normalizar_busca(texto)
    alvo_codigo = _normalizar_codigo(texto)
    base = _indop_lista()
    if alvo:
        base = [r for r in base if alvo in _normalizar_busca(r["caracteristica"])
                or alvo in _normalizar_busca(r["tipo_operacao"])
                or (alvo_codigo and alvo_codigo in r["codigo"])]
    return [formatar_indop(r) for r in base[:limite]]


def alerta_ctn_regime(texto_ou_codigo_ctn: str, regime: str) -> str:
    """Aviso próprio do ADGE (não é rejeição do leiaute): quando o CTN escolhido costuma
    aparecer associado a um Anexo do Simples Nacional (ou é impeditivo ao Simples) e a
    empresa está num regime diferente. Devolve "" quando não há nada a avisar."""
    codigo = _so_digitos(extrair_codigo_ctn(texto_ou_codigo_ctn))
    if len(codigo) < 4:
        return ""
    pistas = _alerta_regime().get(codigo[:4], [])
    if not pistas:
        return ""
    impeditivas = [p for p in pistas if p["cod_ativ_sn"] == "IMP"]
    if impeditivas and regime in ("simples", "mei"):
        return ("Alerta do ADGE (referência Anexo VIII da Receita, não é regra do leiaute "
                "nacional): este CTN costuma ser uma atividade IMPEDITIVA ao Simples Nacional. "
                "Confira se esta empresa pode mesmo estar no Simples/MEI com este serviço.")
    if regime not in ("simples", "mei"):
        anexos = sorted({p["descricao_ativ_sn"] for p in pistas if p["cod_ativ_sn"] != "IMP" and p["descricao_ativ_sn"]})
        if anexos:
            return ("Alerta do ADGE (referência Anexo VIII da Receita, não é regra do leiaute "
                     "nacional): este CTN costuma aparecer associado ao Simples Nacional (" +
                     "; ".join(anexos) + "), mas a empresa está no regime " + regime +
                     ". Confira se o CTN está certo para este caso.")
    return ""
