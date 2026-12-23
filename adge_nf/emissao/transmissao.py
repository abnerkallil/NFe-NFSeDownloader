"""Envio da DPS assinada ao Sefin Nacional (`POST /nfse`) e tratamento de erro: nota com erro fica
pendente (quem chama grava `status="pendente"` no histórico, com o motivo) e as outras seguem,
igual ao comportamento que o Downloader já tem para lotes de NSU — uma chamada por nota, devolvendo
sucesso ou erro recuperável, nunca levantando por uma nota ruim sozinha.

Host/recursos confirmados em 20/11/2026 contra o manual oficial ("Manual dos Contribuintes -
Sistema Nacional NFS-e: Guia para utilização das API's do Emissor Público Nacional", v1.0,
17/03/2025, gov.br/nfse/.../documentacao-tecnica/documentacao-atual) — seção 1.3.2:
- `POST /nfse`: "Geração SÍNCRONA de NFS-e" — a resposta do próprio POST já vem com a NFS-e gerada
  ou o erro de rejeição (não precisa consultar depois, exceto se a conexão cair no meio).
- `GET /nfse/{chaveAcesso}`: consulta por chave de acesso.
- `GET/HEAD /dps/{id}`: recupera a chave de acesso a partir do identificador da DPS (útil quando a
  conexão cai e não dá pra saber se a nota foi gerada — ver `consultar_por_identificador_dps`).
- Seção 1.6: existe um ambiente de PRODUÇÃO RESTRITA/homologação separado para este lado (emissão),
  `sefin.producaorestrita.nfse.gov.br` — a pesquisa anterior achou só o de distribuição
  (`adn.producaorestrita.nfse.gov.br`, outra API) e concluiu (errado) que não havia homologação
  para emissão.

Confirmado em 22/12/2026 contra a Swagger oficial v2 (`sefin.nfse.gov.br/v2/docs`, arquivo
`swagger.json` enviado pelo Abner; definitions `NFSePostRequest`, `NFSePostResponseSucesso`,
`NFSePostResponseErro`, `ResponseErro`, `MensagemProcessamento`): corpo JSON
`{"dpsXmlGZipB64": "<base64 do gzip do XML assinado>"}`; sucesso é HTTP 201 com
`{"tipoAmbiente", "versaoAplicativo", "dataHoraProcessamento", "idDps", "chaveAcesso",
"nfseXmlGZipB64", "alertas": [{"codigo", "descricao", "complemento"}, ...]}` (campo `alertas` é
opcional/`readOnly`). Não existe campo `codigoStatus` nesse schema — o comentário anterior citava
um `"codigoStatus": 100` que não está na Swagger oficial; removido nesta revisão. Erro de negócio é
HTTP 400/403/500 com `{"erros": [{"codigo", "descricao", "complemento"}, ...]}` (lista, só em
`POST /nfse`); os demais endpoints usam `ResponseErro`, com `erro` no singular (objeto único) — ver
`_mensagem_erro`."""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import re
from dataclasses import dataclass, field

from ..core import ErroAdge

HOST_SEFIN_PRODUCAO = "https://sefin.nfse.gov.br/SefinNacional"
HOST_SEFIN_HOMOLOGACAO = "https://sefin.producaorestrita.nfse.gov.br/API/SefinNacional"
"""Confirmado em 23/11/2026 contra a página oficial "APIs - Prod. Restrita e Produção"
(gov.br/nfse/.../apis-prod-restrita-e-producao, atualizada 20/08/2026): a produção RESTRITA leva
`/API/` no caminho, a produção de verdade NÃO leva — é assimétrico mesmo, não erro de digitação."""

TP_AMB_PRODUCAO, TP_AMB_HOMOLOGACAO = "1", "2"

AMBIENTE_1, AMBIENTE_2 = "1", "2"
"""Eixo diferente de `TP_AMB_*`: `TP_AMB_*` é o `tpAmb` já escrito dentro do XML (produção real vs.
produção restrita/homologação, mesmo Ambiente Nacional). `AMBIENTE_*` é o par host/leiaute da
Etapa 5.2 do PLANO-ATUALIZACAO-FISCAL.md — `AMBIENTE_1` é o Ambiente Nacional de hoje (leiaute
1.01, hosts abaixo); `AMBIENTE_2` é o novo endpoint `/v2/` (leiaute 1.02), ainda sem confirmação
oficial (Etapa 5.1). `empresa["emissao"]["ambiente"]` (`config_schema.py`) decide qual dos dois
uma empresa usa; por padrão `AMBIENTE_1`, idêntico ao comportamento de antes desta etapa."""

HOST_SEFIN_PRODUCAO_AMBIENTE2 = "https://sefin.nfse.gov.br/v2"
HOST_SEFIN_HOMOLOGACAO_AMBIENTE2 = "https://sefin.producaorestrita.nfse.gov.br/API/v2"
"""Confirmado em 22/12/2026 contra a Swagger oficial v2 enviada pelo Abner (`swagger.json` de
`sefin.nfse.gov.br/v2/docs`): `"host": "sefin.nfse.gov.br"`, `"basePath": "/v2/"`, e os paths
`/nfse`, `/nfse/{chaveAcesso}`, `/nfse/{chaveAcesso}/eventos` — a URL final do envio é
`https://sefin.nfse.gov.br/v2/nfse`, não `.../v2/nfse/nfse`. Por isso estas constantes NÃO levam
mais o `/nfse` final: `enviar`/`consultar_por_chave`/`cancelar` já acrescentam `/nfse` (e
`/eventos`) ao resultado de `_host(...)`, igual ao padrão do Ambiente 1 acima — tê-lo também aqui
duplicava o segmento e gerava `/v2/nfse/nfse`, URL inexistente; corrigido nesta revisão.

A Swagger oficial só documenta o host de produção (`sefin.nfse.gov.br`), não o de
homologação/produção-restrita deste Ambiente 2. `HOST_SEFIN_HOMOLOGACAO_AMBIENTE2` mantém o
`/API/` antes de `/v2` por analogia com o Ambiente 1 (`HOST_SEFIN_HOMOLOGACAO`, esse sim
confirmado pelo manual oficial) — isso **não está confirmado em fonte oficial** para o Ambiente 2
e segue pendente de teste real (Etapa 5.1). **Ainda não usar para nota real nem supor que funciona
até a Etapa 5.1 testar e confirmar.**"""

AMBIENTE2_PRODUCAO_LIBERADA = True
"""Trava de segurança própria do Ambiente 2 (independente de `PRODUCAO_REAL_LIBERADA`, que é do
Ambiente 1). Liberada em 22/12/2026 por decisão explícita do responsável pelo sistema, sem teste
prévio em produção restrita: o host/path (`HOST_SEFIN_PRODUCAO_AMBIENTE2`) está confirmado contra a
Swagger oficial v2, mas a Swagger não confirma se o leiaute 1.02 com o redutor social por unidade
imobiliária/bens móveis é aceito nesse endpoint — primeiro envio real pode ser rejeitado pela Sefin
Nacional, ou aceito com a regra que o governo de fato validar. Quem mudar isto de novo deve registrar
a data e a razão aqui, sem citar nomes de pessoas."""

PRODUCAO_REAL_LIBERADA = True
"""Trava de segurança: só o Abner muda isto, e só depois de testar em homologação. Liberada em
24/11/2026, depois do teste manual dele confirmar que o certificado da empresa piloto é aceito em
produção de verdade (a própria produção restrita segue bloqueando esse certificado por algo do
lado do governo, ainda sem explicação) — decisão explícita dele: "o importante é funcionar", com
cancelamento disponível se alguma nota sair errada."""

USER_AGENT = "AdgeNFDownloader/2.0.5"
"""`requests` manda "python-requests/x.y" por padrão — um relato de outro desenvolvedor (mesmo
sintoma: 403 do IIS no `/nfse` de homologação, só na chamada de envio, não na de distribuição)
achou que esse tipo de endpoint de governo filtra User-Agent de script genérico. Sem confirmação
oficial, mas risco de aplicar é baixo (só cabeçalho, não muda o conteúdo da DPS nem a assinatura)."""

_HEADERS_JSON = {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
                  "User-Agent": USER_AGENT}


def _host(tp_amb: str, ambiente: str = AMBIENTE_1) -> str:
    if ambiente == AMBIENTE_2:
        return HOST_SEFIN_PRODUCAO_AMBIENTE2 if tp_amb == TP_AMB_PRODUCAO else HOST_SEFIN_HOMOLOGACAO_AMBIENTE2
    return HOST_SEFIN_PRODUCAO if tp_amb == TP_AMB_PRODUCAO else HOST_SEFIN_HOMOLOGACAO


@dataclass
class ResultadoTransmissao:
    sucesso: bool
    numero: str = ""
    chave: str = ""
    xml_retorno: str = ""
    erro: str = ""
    alertas: list[str] = field(default_factory=list)
    """Avisos da NFS-e gerada (campo `alertas` de `NFSePostResponseSucesso` na Swagger oficial
    v2) — não impedem a geração, mas o Abner deve ver antes de considerar a nota 100% ok."""


def _compactar(xml: str) -> str:
    """gzip + base64 — o inverso de `_descompactar`."""
    return base64.b64encode(gzip.compress(xml.encode("utf-8"))).decode("ascii")


def _descompactar(texto_b64: str) -> str:
    return gzip.decompress(base64.b64decode(texto_b64)).decode("utf-8")


_RE_SIGNATURE = re.compile(r"<(?:\w+:)?Signature\b[^>]*>.*?</(?:\w+:)?Signature>", re.DOTALL)


def _xml_sem_assinatura(xml: str) -> str:
    """Tira o bloco `<Signature>`/`<ds:Signature>` (XML-DSig, `assinatura.py`) de um XML já
    assinado — é ali que mora o certificado X.509 do cliente (`<X509Certificate>`) e o valor da
    assinatura; o resto do XML (os dados de negócio da DPS/evento) é exatamente o que foi enviado
    ao governo e o que serve pra diagnosticar um erro de schema como o E1235."""
    return _RE_SIGNATURE.sub("<!-- assinatura (XML-DSig) omitida do log de diagnóstico -->", xml)


def registrar_diagnostico(caminho: str, *, operacao: str, tp_amb: str, ambiente: str, host: str,
                           status_code: int | None, corpo_resposta: str = "", erro: str = "",
                           xml_requisicao: str = "", dh_clique: dt.datetime | None = None,
                           recuo_aplicado_segundos: float | None = None,
                           desvio_medido_segundos: float | None = None) -> None:
    """Acrescenta uma linha JSON ao arquivo local `caminho` — um registro por chamada, para
    diagnosticar o resultado de um envio real contra o governo. Grava data/hora, operação,
    `tp_amb`/`ambiente`, host, status HTTP, corpo da resposta (truncado), erro (se houver), o XML
    enviado (`xml_requisicao`, truncado, sem o bloco `<Signature>` — ver `_xml_sem_assinatura`) e,
    pro ajuste de `dhEmi` (E0008, ver `CalibradorRelogioSefin`): `dh_clique` (o instante real do
    clique, antes do recuo), `recuo_aplicado_segundos` (quanto foi descontado de `dhEmi`) e
    `desvio_medido_segundos` (o quanto o relógio local estava à frente do da Sefin nesta resposta,
    se deu pra medir). **Nunca grava senha nem certificado** — quem chama só tem acesso à `sessao`
    já autenticada (`core.sessao_com_certificado`), nunca à senha em si, e o XML aqui já vem sem a
    assinatura."""
    import json
    registro = {
        "data_hora": dt.datetime.now().isoformat(timespec="seconds"),
        "operacao": operacao, "tp_amb": tp_amb, "ambiente": ambiente, "host": host,
        "status_code": status_code, "corpo_resposta": (corpo_resposta or "")[:2000], "erro": erro,
        "xml_requisicao": (_xml_sem_assinatura(xml_requisicao) if xml_requisicao else "")[:5000],
        "dh_clique": dh_clique.isoformat() if dh_clique else None,
        "recuo_aplicado_segundos": recuo_aplicado_segundos,
        "desvio_medido_segundos": desvio_medido_segundos,
    }
    with open(caminho, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")


RECUO_DHEMI_PADRAO_SEGUNDOS = 60.0
"""Recuo fixo aplicado a `dhEmi` antes de cada envio real (`CalibradorRelogioSefin.margem_segundos`),
pra cobrir o relógio do PC adiantado em relação ao relógio da Sefin Nacional (E0008: "A data e hora
de emissão da DPS deve ser anterior ou igual à data do seu processamento (dhProc)") e a latência de
uma conexão ruim. **Não vem de nenhuma fonte oficial** — nem o manual nem a Swagger definem uma
margem para esse erro (busca feita em 22/12/2026); é uma escolha de engenharia do responsável pelo
sistema, aprovada nessa mesma data. Ajustável; ver também `RECUO_DHEMI_RETENTATIVA_SEGUNDOS`."""

RECUO_DHEMI_RETENTATIVA_SEGUNDOS = 300.0
"""Recuo usado numa única reenvio de uma nota que a Sefin rejeitou com E0008 mesmo com
`RECUO_DHEMI_PADRAO_SEGUNDOS` — tentativa com mais folga, sem travar o lote; quem chama (`emissao_ui.
DialogoEmissao._transmitir_um`) nunca deixa o resultado cruzar para o dia anterior ao do clique."""


def _horario_servidor(resp) -> dt.datetime | None:
    """Tenta ler o relógio da Sefin a partir desta resposta: primeiro `dataHoraProcessamento` do
    corpo JSON (confirmado que aparece tanto em sucesso quanto em erro — Swagger oficial v2, E0008
    inclusive), por ser o relógio que decide o E0008; se não der (corpo não é JSON, ou não tem esse
    campo), cai pro cabeçalho HTTP `Date` (RFC 1123, granularidade de segundo, presente em toda
    resposta HTTP). Devolve `None` se nenhum dos dois der pra interpretar."""
    try:
        corpo = resp.json()
        bruto = corpo.get("dataHoraProcessamento") if isinstance(corpo, dict) else None
        if bruto:
            return dt.datetime.fromisoformat(bruto)
    except Exception:
        pass
    data_header = (getattr(resp, "headers", None) or {}).get("Date")
    if data_header:
        try:
            from email.utils import parsedate_to_datetime
            servidor = parsedate_to_datetime(data_header)
            return servidor if servidor.tzinfo else servidor.replace(tzinfo=dt.timezone.utc)
        except Exception:
            return None
    return None


class CalibradorRelogioSefin:
    """Guarda, durante um lote de envios, o maior desvio já medido entre o relógio local e o da
    Sefin Nacional, a partir de `_horario_servidor` de cada resposta — não persiste entre lotes,
    cada instância começa do zero. `margem_segundos()` nunca devolve menos que `recuo_base_segundos`,
    só sobe (nunca desce) conforme desvios maiores são medidos no mesmo lote."""

    def __init__(self, recuo_base_segundos: float = RECUO_DHEMI_PADRAO_SEGUNDOS):
        self.recuo_base_segundos = recuo_base_segundos
        self.maior_desvio_segundos = 0.0

    def margem_segundos(self) -> float:
        return max(self.recuo_base_segundos, self.maior_desvio_segundos)

    def atualizar(self, momento_local: dt.datetime, resp) -> float | None:
        """Mede o desvio desta resposta (`momento_local` − relógio da Sefin, em segundos; positivo
        quando o PC está à frente) e atualiza o maior já visto no lote, se for maior. Devolve o
        desvio medido desta vez, ou `None` se não deu pra extrair o relógio do servidor."""
        servidor = _horario_servidor(resp)
        if servidor is None:
            return None
        desvio = (momento_local - servidor).total_seconds()
        if desvio > self.maior_desvio_segundos:
            self.maior_desvio_segundos = desvio
        return desvio


def _formatar_mensagem_processamento(msg: dict) -> str:
    """Formata um objeto `MensagemProcessamento` da Swagger oficial v2 (`sefin.nfse.gov.br/v2/docs`,
    definition `MensagemProcessamento`: campos `codigo`/`descricao`/`complemento`, minúsculos).
    Aceita também `Codigo`/`Descricao`/`Complemento` maiúsculos por segurança, mas a fonte oficial
    confirmada usa minúsculo."""
    codigo = msg.get("codigo", msg.get("Codigo", "?"))
    descricao = msg.get("descricao", msg.get("Descricao", ""))
    complemento = msg.get("complemento", msg.get("Complemento", ""))
    texto = f"{codigo}: {descricao}"
    if complemento:
        texto += f" ({complemento})"
    return texto


def _mensagem_erro(status_code: int, texto: str) -> str:
    """Resumo legível de uma resposta de erro HTTP: tenta JSON de negócio primeiro (ex.: E1229 da
    Sefin Nacional), senão o `<title>` de uma página de erro HTML (ex.: IIS "403 - Forbidden"),
    senão o texto cru truncado. Página de erro de servidor/rede (403/502/503 sem JSON) não é
    rejeição da DPS — vale tentar de novo depois, não corrigir a nota.

    Confirmado contra a Swagger oficial v2: `erros` (lista de `MensagemProcessamento`) só existe em
    `NFSePostResponseErro`, resposta de erro do `POST /nfse`; os demais endpoints usados aqui
    (`GET /nfse/{chaveAcesso}`, `GET/HEAD /dps/{id}`, `POST /nfse/{chaveAcesso}/eventos`) usam
    `ResponseErro`, com `erro` no singular (um único objeto, não lista). Esta função aceita os
    dois formatos."""
    if not texto:
        return f"HTTP {status_code}, sem corpo na resposta."
    alvo = texto.strip()
    if alvo.startswith("{") or alvo.startswith("["):
        try:
            import json
            corpo = json.loads(alvo)
            if isinstance(corpo, dict):
                erros = corpo.get("erros")
                if isinstance(erros, list) and erros:
                    partes = [_formatar_mensagem_processamento(e) for e in erros if isinstance(e, dict)]
                    return f"HTTP {status_code} — " + "; ".join(partes)
                erro = corpo.get("erro")
                if isinstance(erro, dict) and erro:
                    return f"HTTP {status_code} — " + _formatar_mensagem_processamento(erro)
            return f"HTTP {status_code}: {alvo[:500]}"
        except ValueError:
            pass
    if "<html" in alvo.lower() or "<!doctype html" in alvo.lower():
        m = re.search(r"<title[^>]*>(.*?)</title>", alvo, re.IGNORECASE | re.DOTALL)
        resumo = re.sub(r"\s+", " ", m.group(1)).strip() if m else "página de erro do servidor"
        return (f"HTTP {status_code} — {resumo}. Isso não é uma rejeição da DPS (não veio em JSON); "
                "parece um bloqueio de rede/servidor (firewall, limite de tentativas, manutenção). "
                "Vale esperar um pouco e tentar de novo antes de mexer na nota.")
    return f"HTTP {status_code}: {alvo[:500]}"


def enviar(xml_assinado: str, sessao, tp_amb: str = TP_AMB_HOMOLOGACAO,
           ambiente: str = AMBIENTE_1, log_path: str | None = None,
           calibrador: "CalibradorRelogioSefin | None" = None,
           dh_clique: dt.datetime | None = None,
           recuo_aplicado_segundos: float | None = None) -> ResultadoTransmissao:
    """Envia uma DPS já assinada (`assinatura.assinar_dps`). `sessao`: a mesma sessão com
    certificado de `core.sessao_com_certificado` (mTLS, montado em todo `https://`). `tp_amb` deve
    bater com o `tpAmb` já escrito dentro do XML (`TP_AMB_HOMOLOGACAO` por padrão, único ambiente
    testável antes do Abner liberar produção); `TP_AMB_PRODUCAO` só é aceito se
    `PRODUCAO_REAL_LIBERADA` estiver True. `ambiente` (Etapa 5.2): `AMBIENTE_1` por padrão, idêntico
    ao comportamento de antes desta etapa; `AMBIENTE_2` usa os hosts `/v2/` ainda não confirmados
    (ver `HOST_SEFIN_PRODUCAO_AMBIENTE2`) e, em `TP_AMB_PRODUCAO`, exige `AMBIENTE2_PRODUCAO_LIBERADA`.
    `log_path` (opcional): quando passado, grava um registro de diagnóstico (`registrar_diagnostico`)
    com a requisição (XML sem a assinatura) e a resposta real do governo — `None` por padrão, sem
    nenhuma mudança de comportamento pra quem não usa. `calibrador` (opcional, E0008): quando
    passado, toda resposta (sucesso ou erro) atualiza o maior desvio de relógio visto no lote
    (`CalibradorRelogioSefin.atualizar`), pra quem chama ajustar `dhEmi` das próximas notas.
    `dh_clique`/`recuo_aplicado_segundos` são só pro log (ver `registrar_diagnostico`) — não mudam
    nada do que é enviado, que já vem pronto dentro de `xml_assinado`. Nunca levanta por erro de
    negócio/rede — devolve `ResultadoTransmissao(sucesso=False, erro=...)` para a nota ficar
    pendente e as outras seguirem; só levanta `ErroAdge` para a trava de produção, que é erro de
    configuração, não de nota. Se a conexão cair sem resposta clara, o erro recomenda conferir com
    `ja_foi_gerada` antes de reenviar (síncrono: reenviar sem checar pode gerar NFS-e duplicada)."""
    if tp_amb == TP_AMB_PRODUCAO and not PRODUCAO_REAL_LIBERADA:
        raise ErroAdge(
            "Transmissão em produção real não está habilitada nesta versão.")
    if ambiente == AMBIENTE_2 and tp_amb == TP_AMB_PRODUCAO and not AMBIENTE2_PRODUCAO_LIBERADA:
        raise ErroAdge(
            "Transmissão em produção real pelo Ambiente 2 não está habilitada nesta versão. "
            "O endpoint /v2/ ainda não tem confirmação oficial.")
    host = _host(tp_amb, ambiente)
    try:
        resp = sessao.post(f"{host}/nfse", json={"dpsXmlGZipB64": _compactar(xml_assinado)},
                            headers=_HEADERS_JSON, timeout=90)
    except Exception as e:  # rede fora, certificado recusado no handshake, timeout etc.
        if log_path:
            registrar_diagnostico(log_path, operacao="enviar", tp_amb=tp_amb, ambiente=ambiente, host=host,
                                   status_code=None, erro=str(e), xml_requisicao=xml_assinado,
                                   dh_clique=dh_clique, recuo_aplicado_segundos=recuo_aplicado_segundos)
        return ResultadoTransmissao(
            sucesso=False,
            erro=f"Conexão interrompida, verificar: não deu pra confirmar se a nota foi gerada ({e}). "
                 "Consulte pela chave/identificador da DPS antes de tentar transmitir de novo.")
    desvio_medido = calibrador.atualizar(dt.datetime.now().astimezone(), resp) if calibrador else None
    if log_path:
        registrar_diagnostico(log_path, operacao="enviar", tp_amb=tp_amb, ambiente=ambiente, host=host,
                               status_code=resp.status_code, corpo_resposta=resp.text, xml_requisicao=xml_assinado,
                               dh_clique=dh_clique, recuo_aplicado_segundos=recuo_aplicado_segundos,
                               desvio_medido_segundos=desvio_medido)
    if resp.status_code not in (200, 201):
        return ResultadoTransmissao(sucesso=False, erro=_mensagem_erro(resp.status_code, resp.text))
    try:
        corpo = resp.json()
        xml_nfse = _descompactar(corpo["nfseXmlGZipB64"])
    except Exception as e:
        return ResultadoTransmissao(sucesso=False, erro=f"Resposta do Sefin Nacional em formato inesperado: {e}")
    alertas_resp = corpo.get("alertas") or []
    alertas = [_formatar_mensagem_processamento(a) for a in alertas_resp if isinstance(a, dict)]
    from .. import core
    try:
        dados = core.parse_documento(xml_nfse)
    except Exception:
        dados = {}
    return ResultadoTransmissao(sucesso=True, numero=dados.get("numero", ""),
                                 chave=dados.get("chave") or corpo.get("chaveAcesso", ""), xml_retorno=xml_nfse,
                                 alertas=alertas)


def consultar_por_chave(chave_acesso: str, sessao, tp_amb: str = TP_AMB_HOMOLOGACAO,
                         ambiente: str = AMBIENTE_1) -> ResultadoTransmissao:
    """`GET /nfse/{chaveAcesso}` — usada para confirmar se uma nota já foi gerada antes de
    retransmitir (ex.: depois de "conexão interrompida, verificar"). `ambiente`: ver `enviar`."""
    try:
        resp = sessao.get(f"{_host(tp_amb, ambiente)}/nfse/{chave_acesso}", headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=60)
    except Exception as e:
        return ResultadoTransmissao(sucesso=False, erro=f"Não consegui consultar o Sefin Nacional: {e}")
    if resp.status_code == 404:
        return ResultadoTransmissao(sucesso=False, erro="Nenhuma NFS-e encontrada com esta chave.")
    if resp.status_code != 200:
        return ResultadoTransmissao(sucesso=False, erro=_mensagem_erro(resp.status_code, resp.text))
    try:
        corpo = resp.json()
        xml_nfse = _descompactar(corpo["nfseXmlGZipB64"])
    except Exception as e:
        return ResultadoTransmissao(sucesso=False, erro=f"Resposta de consulta em formato inesperado: {e}")
    from .. import core
    try:
        dados = core.parse_documento(xml_nfse)
    except Exception:
        dados = {}
    return ResultadoTransmissao(sucesso=True, numero=dados.get("numero", ""), chave=chave_acesso, xml_retorno=xml_nfse)


def ambiente_ativo() -> str:
    return TP_AMB_PRODUCAO if PRODUCAO_REAL_LIBERADA else TP_AMB_HOMOLOGACAO


def cancelar(xml_pedregevt_assinado: str, chave_acesso: str, sessao, tp_amb: str = TP_AMB_HOMOLOGACAO,
             ambiente: str = AMBIENTE_1, log_path: str | None = None) -> ResultadoTransmissao:
    """`POST /nfse/{chaveAcesso}/eventos` (seção 1.5 "API Eventos" do manual oficial, ver
    `eventos.montar_cancelamento_xml`). Mesma trava de produção e mesmo tratamento de erro de
    `enviar` — nunca levanta por erro de negócio/rede. `ambiente`/`log_path`: ver `enviar`."""
    if tp_amb == TP_AMB_PRODUCAO and not PRODUCAO_REAL_LIBERADA:
        raise ErroAdge(
            "Transmissão em produção real não está habilitada nesta versão.")
    if ambiente == AMBIENTE_2 and tp_amb == TP_AMB_PRODUCAO and not AMBIENTE2_PRODUCAO_LIBERADA:
        raise ErroAdge(
            "Transmissão em produção real pelo Ambiente 2 não está habilitada nesta versão. "
            "O endpoint /v2/ ainda não tem confirmação oficial.")
    host = _host(tp_amb, ambiente)
    try:
        resp = sessao.post(f"{host}/nfse/{chave_acesso}/eventos",
                            json={"pedidoRegistroEventoXmlGZipB64": _compactar(xml_pedregevt_assinado)},
                            headers=_HEADERS_JSON, timeout=90)
    except Exception as e:
        if log_path:
            registrar_diagnostico(log_path, operacao="cancelar", tp_amb=tp_amb, ambiente=ambiente, host=host,
                                   status_code=None, erro=str(e), xml_requisicao=xml_pedregevt_assinado)
        return ResultadoTransmissao(
            sucesso=False,
            erro=f"Conexão interrompida, verificar: não deu pra confirmar se o cancelamento foi registrado ({e}). "
                 "Consulte os eventos desta chave antes de tentar de novo.")
    if log_path:
        registrar_diagnostico(log_path, operacao="cancelar", tp_amb=tp_amb, ambiente=ambiente, host=host,
                               status_code=resp.status_code, corpo_resposta=resp.text,
                               xml_requisicao=xml_pedregevt_assinado)
    if resp.status_code not in (200, 201):
        return ResultadoTransmissao(sucesso=False, erro=_mensagem_erro(resp.status_code, resp.text))
    return ResultadoTransmissao(sucesso=True, chave=chave_acesso)
