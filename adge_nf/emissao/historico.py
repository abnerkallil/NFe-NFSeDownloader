"""Histórico de emissão por empresa: um registro por nota transmitida (sucesso ou pendência),
para a tela mostrar o que já foi enviado e para não reenviar o mesmo lançamento duas vezes.
Fica em `%APPDATA%\\AdgeGroup\\NFDownloader\\emissoes\\<id-da-empresa>.json` (mesma pasta de dados
das empresas, ver `store.pasta_dados`), separado do `empresas.json` para não crescer sem limite."""
from __future__ import annotations

import json
from pathlib import Path


def _arquivo(pasta_dados: Path, empresa_id: str) -> Path:
    pasta = Path(pasta_dados) / "emissoes"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta / f"{empresa_id}.json"


def listar(pasta_dados: Path, empresa_id: str) -> list:
    arq = _arquivo(pasta_dados, empresa_id)
    if not arq.exists():
        return []
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except ValueError:
        return []


def registrar(pasta_dados: Path, empresa_id: str, registro: dict) -> None:
    """`registro` esperado: {lancamento_id, competencia, tomador_nome, tomador_documento, valor,
    status ("emitida"|"pendente"|"cancelada"), chave, numero, erro, data_hora, redutor_social}.
    `redutor_social` (opcional): lista `[{"imovel_chave": str, "valor": float}, ...]` — um item por
    unidade imobiliária desta nota que recebeu o ajuste "04" (redutor social), para
    `redutor_abatido_por_imovel` não abater de novo o mesmo imóvel/mês numa nota futura. Um
    cancelamento grava um NOVO registro (mesma chave/numero, `status="cancelada"`) em vez de
    reescrever o original — ver `emissao_ui.TelaNotasEmitidas._cancelar`."""
    arq = _arquivo(pasta_dados, empresa_id)
    registros = listar(pasta_dados, empresa_id)
    registros.append(registro)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(registros, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(arq)


def ja_emitido(pasta_dados: Path, empresa_id: str, lancamento_id: str) -> bool:
    return any(r.get("lancamento_id") == lancamento_id and r.get("status") == "emitida"
              for r in listar(pasta_dados, empresa_id))


def _chave_nota(registro: dict) -> str:
    """Identifica a MESMA nota entre o registro de emissão e o de cancelamento dela (ver
    `registrar`): a chave de acesso quando já existe, senão o `lancamento_id` (nota ainda
    "pendente", sem chave)."""
    return registro.get("chave") or registro.get("lancamento_id", "")


def redutor_abatido_por_imovel(pasta_dados: Path, empresa_id: str) -> dict:
    """Soma, por `(chave_do_imovel, competencia)`, o valor do redutor social já aplicado em notas
    hoje AUTORIZADAS (status final "emitida") deste histórico — para `dps._aplicar_redutor_social`
    não abater de novo o mesmo imóvel no mesmo mês. Uma nota "pendente" (nunca chegou a ser
    autorizada) ou "cancelada" não conta: para cada nota (`_chave_nota`), usa-se o status do
    ÚLTIMO registro dela na lista (cancelar grava um registro novo por cima, não reescreve o
    original - ver `registrar`/`emissao_ui.TelaNotasEmitidas._cancelar`), e só soma o
    `redutor_social` do registro de emissão quando esse status final é "emitida"."""
    registros = listar(pasta_dados, empresa_id)
    status_final: dict[str, str] = {}
    dados_emissao: dict[str, dict] = {}
    for r in registros:
        chave_nota = _chave_nota(r)
        if not chave_nota:
            continue
        status_final[chave_nota] = r.get("status")
        if r.get("status") == "emitida":
            dados_emissao[chave_nota] = r
    totais: dict[tuple, float] = {}
    for chave_nota, status in status_final.items():
        if status != "emitida":
            continue
        registro = dados_emissao.get(chave_nota)
        if not registro:
            continue
        for item in registro.get("redutor_social") or []:
            imovel_chave = item.get("imovel_chave", "")
            if not imovel_chave:
                continue
            chave = (imovel_chave, registro.get("competencia", ""))
            totais[chave] = totais.get(chave, 0.0) + float(item.get("valor") or 0.0)
    return totais


def proximo_numero_dps(pasta_dados: Path, empresa_id: str, serie: str = "1") -> int:
    """Próximo nDPS da série: maior número já usado (emitido ou pendente, para não colidir com
    uma transmissão em andamento) + 1. Números nunca são reaproveitados, mesmo que uma nota
    pendente seja depois abandonada — mais seguro do que arriscar duplicidade de nDPS."""
    usados = [int(r["numero"]) for r in listar(pasta_dados, empresa_id)
              if r.get("serie", "1") == serie and str(r.get("numero", "")).isdigit()]
    return max(usados, default=0) + 1
