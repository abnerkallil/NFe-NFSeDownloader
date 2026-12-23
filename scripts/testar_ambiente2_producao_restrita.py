"""Teste manual da Etapa 5.1 (PLANO-ATUALIZACAO-FISCAL.md) — Fase 5, Dev Transmissão e Ambiente.

Tenta enviar uma DPS de teste (leiaute 1.02) para o candidato de endpoint do Ambiente 2
(`transmissao.HOST_SEFIN_HOMOLOGACAO_AMBIENTE2`, NÃO CONFIRMADO), SEMPRE em produção restrita —
nunca em produção real. Roda fora da tela de emissão, por decisão do Abner (21/12/2026): sem botão
novo na interface, sem gravar histórico, sem marcar nota como emitida. Usa a mesma empresa e o
mesmo certificado já configurados no app (hoje, só a empresa piloto do Ambiente 2).

Como rodar (veja também o roteiro em português, `scripts/ROTEIRO-TESTE-AMBIENTE2.md`):
    python scripts/testar_ambiente2_producao_restrita.py

Segurança:
- `TP_AMB` fica fixo em `transmissao.TP_AMB_HOMOLOGACAO` (produção restrita) como uma constante
  deste script — nunca lê `transmissao.ambiente_ativo()` (que é produção real para todo mundo
  hoje). Não existe nenhum jeito deste script, do jeito que está escrito, de mandar algo para
  produção real.
- `transmissao.AMBIENTE2_PRODUCAO_LIBERADA` continua `False` e nem precisa mudar: essa trava só
  bloqueia `tp_amb=TP_AMB_PRODUCAO`, e este script nunca usa isso — não foi preciso criar uma trava
  nova pra este teste.
- A senha do certificado é pedida na hora (sem eco na tela) e nunca é gravada em lugar nenhum,
  nem no arquivo de log.
- Não chama `historico.registrar` nem `arquivo.salvar_xml_emitido` — a NFS-e de teste (se o
  servidor aceitar) fica só na produção restrita do governo, sem nenhum rastro no app.
- O arquivo de log (JSON, uma linha por chamada) grava a URL, o status HTTP e o corpo da resposta
  — nunca a senha nem o certificado.
"""
from __future__ import annotations

import getpass
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf import core  # noqa: E402
from adge_nf.core import ErroAdge  # noqa: E402
from adge_nf.emissao import assinatura, config_schema as es, dps, lancamento as lanc_mod, transmissao  # noqa: E402
from adge_nf.store import Armazenamento  # noqa: E402

TP_AMB_FIXO = transmissao.TP_AMB_HOMOLOGACAO  # produção restrita — nunca mudar sem aprovação do Abner
AMBIENTE_FIXO = transmissao.AMBIENTE_2
VERSAO_LEIAUTE_FIXA = "1.02"

NOME_EMPRESA_PADRAO = ""  # sem padrão fixo: digite o nome exato da empresa ao rodar
TOMADOR_TESTE_NOME = "TOMADOR DE TESTE - AMBIENTE 2 (NAO E NOTA REAL)"
TOMADOR_TESTE_CNPJ = "22222222000122"  # mesmo CNPJ de teste já usado em tests/fixtures.py
SERIE_TESTE = "99"
NUMERO_TESTE = 999999999  # bem distinto de qualquer numeração real, pra nunca ser confundido


def localizar_empresa(store: Armazenamento, nome_busca: str) -> dict | None:
    nome_busca = nome_busca.strip().lower()
    for emp in store.dados.get("empresas", []):
        if nome_busca in emp.get("nome", "").strip().lower():
            return emp
    return None


def montar_dps_teste(empresa: dict) -> tuple[str, dict]:
    """Monta a DPS de teste com os próprios dados da empresa (prestador, perfil), mas um tomador
    sintético e claramente marcado como teste. Levanta `ErroAdge` se a empresa não estiver
    configurada o bastante (mesmo erro que a tela de emissão mostraria)."""
    cfg = es.migrar(empresa.get("emissao"))
    perfil = es.perfil_por_id(cfg, cfg.get("perfil_padrao_id")) or (cfg["perfis"][0] if cfg["perfis"] else None)
    if perfil is None:
        raise ErroAdge("Esta empresa não tem nenhum perfil de serviço cadastrado "
                        "(\"Configurar para Emissão de Notas\" > Perfis de serviço).")
    lanc = lanc_mod.Lancamento(
        tomador_nome=TOMADOR_TESTE_NOME, tomador_documento=TOMADOR_TESTE_CNPJ,
        valor=1.00, competencia=_competencia_atual(), origem="manual",
        observacoes="Lançamento de teste do script testar_ambiente2_producao_restrita.py — não é nota real.",
    )
    # Tomador com CNPJ precisa de endereço nacional completo na DPS (E0235) — como é um tomador
    # sintético, de teste, reaproveita o próprio endereço/município cadastrado da empresa.
    endereco_prestador = cfg.get("endereco") or {}
    tomador_teste = {"endereco": {**es.endereco_padrao(), **endereco_prestador,
                                   "municipio": cfg.get("municipio", ""), "uf": cfg.get("uf", ""),
                                   "codigo_municipio_ibge": cfg.get("codigo_municipio_ibge", "")}}
    campos = dps.montar_campos(empresa, cfg, perfil, tomador_teste, lanc)
    xml = dps.montar_xml(campos, serie=SERIE_TESTE, numero=NUMERO_TESTE, ambiente=TP_AMB_FIXO,
                          versao_leiaute=VERSAO_LEIAUTE_FIXA)
    return xml, cfg


def _competencia_atual() -> str:
    import datetime
    hoje = datetime.date.today()
    return f"{hoje.year:04d}-{hoje.month:02d}"


def principal() -> int:
    assert TP_AMB_FIXO == transmissao.TP_AMB_HOMOLOGACAO, \
        "Trava de segurança: este script só pode testar em produção restrita."

    print("=== Teste do Ambiente 2 em produção restrita (Etapa 5.1) ===")
    print("Isto NÃO emite uma nota real. Nada é gravado no histórico do app.\n")

    store = Armazenamento()
    nome = input("Nome da empresa a testar: ").strip() or NOME_EMPRESA_PADRAO
    emp = localizar_empresa(store, nome)
    if emp is None:
        print(f"\nNão encontrei nenhuma empresa com \"{nome}\" no nome. Confira o nome exato no app e tente de novo.")
        return 1

    ambiente_cfg = (emp.get("emissao") or {}).get("ambiente", "1")
    if ambiente_cfg != "2":
        print(f"\nA empresa \"{emp['nome']}\" está configurada no Ambiente {ambiente_cfg}, não no Ambiente 2.")
        print("Vá em \"Configurar para Emissão de Notas\" e mude o \"Ambiente de transmissão da NFS-e\" "
              "para Ambiente 2 antes de rodar este teste.")
        return 1

    pfx = emp.get("pfx", "")
    if not pathlib.Path(pfx).is_file():
        print(f"\nEsta empresa não tem um certificado A1 (.pfx) cadastrado (procurei em: {pfx or '(vazio)'}).")
        return 1

    senha = getpass.getpass(f"Senha do certificado de \"{emp['nome']}\" (não aparece na tela, não é gravada): ")
    if not senha:
        print("\nSenha vazia — cancelado.")
        return 1

    try:
        xml, _cfg = montar_dps_teste(emp)
    except ErroAdge as e:
        print(f"\nNão consegui montar a DPS de teste: {e}")
        return 1

    try:
        xml_assinado = assinatura.assinar_dps(xml, pfx, senha)
    except ErroAdge as e:
        print(f"\nNão consegui assinar a DPS: {e}")
        return 1

    try:
        sessao = core.sessao_com_certificado(pfx, senha)
    except ErroAdge as e:
        print(f"\nCertificado recusado: {e}")
        return 1
    senha = None  # não precisa mais; não fica guardada no script depois daqui

    pasta_logs = pathlib.Path(__file__).resolve().parent / "logs-teste-ambiente2"
    pasta_logs.mkdir(exist_ok=True)
    import datetime
    log_path = pasta_logs / f"teste-ambiente2-{datetime.datetime.now():%Y%m%d-%H%M%S}.jsonl"

    host_tentado = transmissao.HOST_SEFIN_HOMOLOGACAO_AMBIENTE2
    print(f"\nEnviando para (candidato, NÃO CONFIRMADO): {host_tentado}/nfse")
    print("Isso pode demorar até 90 segundos...\n")

    resultado = transmissao.enviar(xml_assinado, sessao, tp_amb=TP_AMB_FIXO, ambiente=AMBIENTE_FIXO,
                                    log_path=str(log_path))

    print("=== Resultado ===")
    if resultado.sucesso:
        print("SUCESSO — o servidor aceitou a DPS de teste.")
        print(f"Chave de acesso: {resultado.chave}")
        print(f"Número da NFS-e (produção restrita, não é nota real): {resultado.numero}")
    else:
        print("NÃO teve sucesso. Erro devolvido pelo servidor:")
        print(resultado.erro)
    print(f"\nLog detalhado (envie este arquivo de volta): {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
