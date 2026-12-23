"""Envio da DPS assinada (`transmissao.enviar`): host/recurso fixos confirmados contra o manual
oficial do Emissor Público Nacional + convergência de fontes de mercado (ver docstring do módulo),
envelope JSON com gzip+base64, trava de produção, e tratamento de erro sem levantar por nota ruim —
a sessão com certificado é mockada aqui (`SessaoFalsa`/`Resposta` fake), nunca uma rede de verdade."""
import base64
import gzip
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf.core import ErroAdge
from adge_nf.emissao import transmissao

XML_NFSE_SUCESSO = (
    '<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse">'
    '<infNFSe Id="NFS41137000123456780001900000010000000000000011">'
    '<nNFSe>11</nNFSe></infNFSe></NFSe>'
)


def _corpo_sucesso(xml_nfse: str = XML_NFSE_SUCESSO, chave: str = "") -> str:
    b64 = base64.b64encode(gzip.compress(xml_nfse.encode("utf-8"))).decode("ascii")
    corpo = {"codigoStatus": 100, "nfseXmlGZipB64": b64}
    if chave:
        corpo["chaveAcesso"] = chave
    return json.dumps(corpo)


class Resposta:
    def __init__(self, status_code: int, text: str, headers: dict | None = None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}

    def json(self):
        return json.loads(self.text)


class SessaoFalsa:
    """Registra a chamada feita por `enviar()`/`consultar_por_chave()` em vez de bater numa rede."""

    def __init__(self, resposta: Resposta):
        self.resposta = resposta
        self.chamadas = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.chamadas.append({"url": url, "json": json, "headers": headers, "timeout": timeout})
        return self.resposta

    def get(self, url, headers=None, timeout=None):
        self.chamadas.append({"url": url, "headers": headers, "timeout": timeout})
        return self.resposta


class SessaoQueLevantaExcecao:
    def post(self, *a, **k):
        raise ConnectionError("rede fora do ar (simulado)")

    def get(self, *a, **k):
        raise ConnectionError("rede fora do ar (simulado)")


class ConstantesConfirmadasPelaPesquisa(unittest.TestCase):
    def test_hosts_producao_e_homologacao(self):
        self.assertEqual(transmissao.HOST_SEFIN_PRODUCAO, "https://sefin.nfse.gov.br/SefinNacional")
        self.assertEqual(transmissao.HOST_SEFIN_HOMOLOGACAO, "https://sefin.producaorestrita.nfse.gov.br/API/SefinNacional")


class AmbienteEtapa52(unittest.TestCase):
    """Etapa 5.2: `ambiente` escolhe o par host/leiaute de transmissão junto com `tp_amb` (que
    continua sendo o `tpAmb` de produção real vs. restrita, eixo diferente). `AMBIENTE_1` por
    padrão reproduz exatamente os hosts de hoje; `AMBIENTE_2` é o piloto com o host `/v2/` ainda
    não confirmado (Etapa 5.1) e precisa de `AMBIENTE2_PRODUCAO_LIBERADA` para produção real."""

    def test_ambiente_1_e_o_padrao_e_bate_nos_hosts_de_hoje(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO)
        self.assertEqual(sessao.chamadas[0]["url"], f"{transmissao.HOST_SEFIN_HOMOLOGACAO}/nfse")

    def test_ambiente_1_explicito_bate_no_mesmo_host_de_producao(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_PRODUCAO, ambiente=transmissao.AMBIENTE_1)
        self.assertEqual(sessao.chamadas[0]["url"], f"{transmissao.HOST_SEFIN_PRODUCAO}/nfse")

    def test_ambiente_2_em_homologacao_bate_no_host_v2_candidato(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO, ambiente=transmissao.AMBIENTE_2)
        self.assertEqual(sessao.chamadas[0]["url"], f"{transmissao.HOST_SEFIN_HOMOLOGACAO_AMBIENTE2}/nfse")

    def test_ambiente_2_em_producao_real_liberado_bate_no_host_de_producao(self):
        self.assertTrue(transmissao.AMBIENTE2_PRODUCAO_LIBERADA)
        sessao = SessaoFalsa(Resposta(201, _corpo_sucesso()))
        transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_PRODUCAO, ambiente=transmissao.AMBIENTE_2)
        self.assertEqual(sessao.chamadas[0]["url"], f"{transmissao.HOST_SEFIN_PRODUCAO_AMBIENTE2}/nfse")

    def test_cancelar_ambiente_2_em_producao_real_liberado_bate_no_host_de_producao(self):
        sessao = SessaoFalsa(Resposta(200, "{}"))
        transmissao.cancelar("<pedRegEvento/>", "chave-qualquer", sessao,
                              tp_amb=transmissao.TP_AMB_PRODUCAO, ambiente=transmissao.AMBIENTE_2)
        self.assertEqual(sessao.chamadas[0]["url"],
                          f"{transmissao.HOST_SEFIN_PRODUCAO_AMBIENTE2}/nfse/chave-qualquer/eventos")

    def test_cancelar_ambiente_2_em_homologacao_bate_no_host_v2_candidato(self):
        sessao = SessaoFalsa(Resposta(200, "{}"))
        transmissao.cancelar("<pedRegEvento/>", "chave-qualquer", sessao,
                              tp_amb=transmissao.TP_AMB_HOMOLOGACAO, ambiente=transmissao.AMBIENTE_2)
        self.assertTrue(sessao.chamadas[0]["url"].startswith(transmissao.HOST_SEFIN_HOMOLOGACAO_AMBIENTE2))

    def test_consultar_por_chave_ambiente_2_bate_no_host_v2_candidato(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        transmissao.consultar_por_chave("chave-qualquer", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                         ambiente=transmissao.AMBIENTE_2)
        self.assertTrue(sessao.chamadas[0]["url"].startswith(transmissao.HOST_SEFIN_HOMOLOGACAO_AMBIENTE2))

    def test_enviar_sem_passar_ambiente_continua_identico_a_antes_desta_etapa(self):
        """Nenhuma empresa muda de ambiente sem alteração manual: quem não passa `ambiente`
        (código antigo, ou empresa que nunca mexeu na config) continua batendo no Ambiente 1."""
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        transmissao.enviar("<DPS/>", sessao)
        self.assertEqual(sessao.chamadas[0]["url"], f"{transmissao.HOST_SEFIN_HOMOLOGACAO}/nfse")


class TravaDeProducao(unittest.TestCase):
    """Liberada em 24/11/2026: o Abner testou manualmente (navegador, certificado da Ferreira
    Maria) que a produção de verdade aceita o certificado — só a produção RESTRITA segue recusando
    por um motivo do lado do governo, ainda sem explicação (chamado aberto). Decisão dele: "o
    importante é funcionar", com cancelamento disponível se alguma nota sair errada."""

    def test_ligada(self):
        self.assertTrue(transmissao.PRODUCAO_REAL_LIBERADA)

    def test_ambiente_ativo_e_producao(self):
        self.assertEqual(transmissao.ambiente_ativo(), transmissao.TP_AMB_PRODUCAO)

    def test_enviar_em_producao_funciona_liberado(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        resultado = transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_PRODUCAO)
        self.assertTrue(resultado.sucesso)

    def test_enviar_em_homologacao_continua_funcionando(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        resultado = transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO)
        self.assertTrue(resultado.sucesso)


class EnvioComSucesso(unittest.TestCase):
    def test_manda_pro_recurso_certo_em_json_gzip_base64(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        transmissao.enviar("<DPS>conteudo</DPS>", sessao)
        self.assertEqual(len(sessao.chamadas), 1)
        chamada = sessao.chamadas[0]
        self.assertEqual(chamada["url"], f"{transmissao.HOST_SEFIN_HOMOLOGACAO}/nfse")
        self.assertEqual(chamada["headers"]["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(chamada["headers"]["User-Agent"], transmissao.USER_AGENT)
        self.assertIn("dpsXmlGZipB64", chamada["json"])
        descompactado = gzip.decompress(base64.b64decode(chamada["json"]["dpsXmlGZipB64"])).decode("utf-8")
        self.assertEqual(descompactado, "<DPS>conteudo</DPS>")

    def test_resultado_traz_numero_e_chave_da_resposta(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertTrue(resultado.sucesso)
        self.assertEqual(resultado.numero, "11")
        self.assertEqual(resultado.chave, "41137000123456780001900000010000000000000011")
        self.assertEqual(resultado.erro, "")

    def test_chave_cai_pro_campo_da_resposta_quando_o_xml_nao_tem(self):
        xml_sem_chave = '<NFSe xmlns="http://www.sped.fazenda.gov.br/nfse"><infNFSe><nNFSe>5</nNFSe></infNFSe></NFSe>'
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso(xml_sem_chave, chave="chave-da-resposta")))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertEqual(resultado.chave, "chave-da-resposta")


class EnvioComErro(unittest.TestCase):
    def test_http_diferente_de_200_201_nao_levanta_fica_pendente(self):
        sessao = SessaoFalsa(Resposta(400, "erro de negócio qualquer"))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("400", resultado.erro)

    def test_falha_de_rede_nao_levanta_e_pede_para_conferir_antes_de_reenviar(self):
        resultado = transmissao.enviar("<DPS/>", SessaoQueLevantaExcecao())
        self.assertFalse(resultado.sucesso)
        self.assertIn("Conexão interrompida", resultado.erro)

    def test_resposta_201_tambem_e_sucesso(self):
        sessao = SessaoFalsa(Resposta(201, _corpo_sucesso()))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertTrue(resultado.sucesso)

    def test_resposta_sem_o_campo_esperado_nao_levanta_fica_pendente(self):
        sessao = SessaoFalsa(Resposta(200, json.dumps({"codigoStatus": 100})))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("formato inesperado", resultado.erro)


class ErroComPaginaHtml(unittest.TestCase):
    """Bloqueio de rede/servidor (ex.: 403 do IIS) não vem em JSON — vira uma página HTML genérica.
    O motivo precisa ficar legível (o título da página), não o HTML cru, e precisa deixar claro que
    isso não é uma rejeição de negócio da DPS."""
    HTML_403 = ('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN">\r\n<html><head>'
                '<title>403 - Forbidden: Access is denied.</title></head><body>...</body></html>')

    def test_403_com_pagina_html_do_iis(self):
        sessao = SessaoFalsa(Resposta(403, self.HTML_403))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("403 - Forbidden: Access is denied.", resultado.erro)
        self.assertNotIn("<html>", resultado.erro)
        self.assertIn("não é uma rejeição da DPS", resultado.erro)

    def test_erro_de_negocio_json_continua_mostrando_o_codigo(self):
        sessao = SessaoFalsa(Resposta(400, '{"erros": [{"Codigo": "E1229", "Descricao": "Xml não UTF-8."}]}'))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertIn("E1229", resultado.erro)
        self.assertIn("Xml não UTF-8.", resultado.erro)


class ConsultaPorChave(unittest.TestCase):
    def test_consulta_com_sucesso(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        resultado = transmissao.consultar_por_chave("41137000123456780001900000010000000000000011", sessao)
        self.assertTrue(resultado.sucesso)
        self.assertEqual(resultado.numero, "11")
        self.assertEqual(sessao.chamadas[0]["headers"]["User-Agent"], transmissao.USER_AGENT)

    def test_404_nao_levanta_fica_erro_recuperavel(self):
        sessao = SessaoFalsa(Resposta(404, ""))
        resultado = transmissao.consultar_por_chave("chave-inexistente", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("Nenhuma NFS-e", resultado.erro)


class Cancelar(unittest.TestCase):
    def test_cancelamento_com_sucesso_manda_user_agent(self):
        sessao = SessaoFalsa(Resposta(200, "{}"))
        resultado = transmissao.cancelar("<pedRegEvento/>", "chave-qualquer", sessao)
        self.assertTrue(resultado.sucesso)
        self.assertEqual(resultado.chave, "chave-qualquer")
        chamada = sessao.chamadas[0]
        self.assertTrue(chamada["url"].endswith("/nfse/chave-qualquer/eventos"))
        self.assertEqual(chamada["headers"]["User-Agent"], transmissao.USER_AGENT)
        self.assertIn("pedidoRegistroEventoXmlGZipB64", chamada["json"])

    def test_cancelamento_recusado_nao_levanta(self):
        sessao = SessaoFalsa(Resposta(403, "<html><title>403 - Forbidden: Access is denied.</title></html>"))
        resultado = transmissao.cancelar("<pedRegEvento/>", "chave-qualquer", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("403 - Forbidden", resultado.erro)


class CalibradorRelogioSefinTestes(unittest.TestCase):
    """E0008 ("dhEmi deve ser anterior ou igual a dhProc"): achado em 22/12/2026 pelo log real de
    um envio rejeitado (PC 2,4s à frente do relógio da Sefin). Recuo fixo + calibração automática
    pelo relógio do próprio governo, sem depender de nenhum número oficial (não existe um)."""

    def test_margem_comeca_no_recuo_base_sem_nenhuma_resposta(self):
        cal = transmissao.CalibradorRelogioSefin()
        self.assertEqual(cal.margem_segundos(), transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS)

    def test_le_desvio_do_dataHoraProcessamento_do_corpo(self):
        import datetime as dt
        servidor = dt.datetime(2026, 12, 22, 11, 32, 55, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
        local = servidor + dt.timedelta(seconds=90)
        resp = Resposta(400, json.dumps({"dataHoraProcessamento": servidor.isoformat(),
                                          "erros": [{"codigo": "E0008", "descricao": "..."}]}))
        cal = transmissao.CalibradorRelogioSefin()
        desvio = cal.atualizar(local, resp)
        self.assertAlmostEqual(desvio, 90.0, places=3)
        self.assertEqual(cal.margem_segundos(), 90.0)  # maior que o recuo base (60s)

    def test_cai_pro_cabecalho_http_date_quando_corpo_nao_tem_o_campo(self):
        import datetime as dt
        from email.utils import format_datetime
        servidor = dt.datetime(2026, 12, 22, 11, 32, 55, tzinfo=dt.timezone.utc)
        local = servidor + dt.timedelta(seconds=10)
        resp = Resposta(200, json.dumps({"ok": True}), headers={"Date": format_datetime(servidor, usegmt=True)})
        cal = transmissao.CalibradorRelogioSefin()
        desvio = cal.atualizar(local, resp)
        self.assertAlmostEqual(desvio, 10.0, places=0)

    def test_devolve_none_sem_relogio_do_servidor(self):
        resp = Resposta(500, "não é json nem tem Date")
        cal = transmissao.CalibradorRelogioSefin()
        import datetime as dt
        self.assertIsNone(cal.atualizar(dt.datetime.now().astimezone(), resp))
        self.assertEqual(cal.margem_segundos(), transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS)

    def test_margem_nunca_desce_so_sobe_com_desvio_maior_no_mesmo_lote(self):
        import datetime as dt
        servidor = dt.datetime(2026, 12, 22, 11, 32, 55, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
        cal = transmissao.CalibradorRelogioSefin()
        resp_desvio_grande = Resposta(200, json.dumps({"dataHoraProcessamento": servidor.isoformat()}))
        cal.atualizar(servidor + dt.timedelta(seconds=120), resp_desvio_grande)
        self.assertEqual(cal.margem_segundos(), 120.0)
        resp_desvio_pequeno = Resposta(200, json.dumps({"dataHoraProcessamento": servidor.isoformat()}))
        cal.atualizar(servidor + dt.timedelta(seconds=5), resp_desvio_pequeno)
        self.assertEqual(cal.margem_segundos(), 120.0)  # não desce

    def test_enviar_com_calibrador_atualiza_e_grava_desvio_no_log(self):
        import datetime as dt
        servidor = dt.datetime(2026, 12, 22, 11, 32, 55, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
        corpo = json.dumps({"dataHoraProcessamento": servidor.isoformat(), **json.loads(_corpo_sucesso())})
        sessao = SessaoFalsa(Resposta(200, corpo))
        cal = transmissao.CalibradorRelogioSefin()
        clique = servidor + dt.timedelta(seconds=75)
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO, ambiente=transmissao.AMBIENTE_2,
                                log_path=caminho, calibrador=cal, dh_clique=clique, recuo_aplicado_segundos=60.0)
            registro = json.loads(pathlib.Path(caminho).read_text(encoding="utf-8").strip())
        self.assertEqual(registro["recuo_aplicado_segundos"], 60.0)
        self.assertEqual(registro["dh_clique"], clique.isoformat())
        self.assertIsNotNone(registro["desvio_medido_segundos"])
        self.assertGreater(cal.margem_segundos(), transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS)


class DiagnosticoEtapa51(unittest.TestCase):
    """`log_path` (Etapa 5.1, opcional): registra a resposta real do governo pra o Abner devolver
    sem precisar de acesso ao código — nunca muda o resultado nem o comportamento de quem não usa."""

    def test_enviar_com_sucesso_grava_um_registro_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
            transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            linhas = pathlib.Path(caminho).read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(linhas), 1)
            registro = json.loads(linhas[0])
            self.assertEqual(registro["operacao"], "enviar")
            self.assertEqual(registro["ambiente"], transmissao.AMBIENTE_2)
            self.assertEqual(registro["tp_amb"], transmissao.TP_AMB_HOMOLOGACAO)
            self.assertEqual(registro["host"], transmissao.HOST_SEFIN_HOMOLOGACAO_AMBIENTE2)
            self.assertEqual(registro["status_code"], 200)
            self.assertNotIn("senha", json.dumps(registro).lower())
            self.assertNotIn("pfx", json.dumps(registro).lower())

    def test_enviar_com_erro_http_tambem_grava(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            sessao = SessaoFalsa(Resposta(403, "<html><title>403 - Forbidden: Access is denied.</title></html>"))
            transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            registro = json.loads(pathlib.Path(caminho).read_text(encoding="utf-8").strip())
            self.assertEqual(registro["status_code"], 403)
            self.assertIn("Forbidden", registro["corpo_resposta"])

    def test_enviar_com_falha_de_rede_grava_sem_status_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            transmissao.enviar("<DPS/>", SessaoQueLevantaExcecao(), tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            registro = json.loads(pathlib.Path(caminho).read_text(encoding="utf-8").strip())
            self.assertIsNone(registro["status_code"])
            self.assertIn("rede fora do ar", registro["erro"])

    def test_cancelar_com_log_path_tambem_grava(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            sessao = SessaoFalsa(Resposta(200, "{}"))
            transmissao.cancelar("<pedRegEvento/>", "chave-qualquer", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                  ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            registro = json.loads(pathlib.Path(caminho).read_text(encoding="utf-8").strip())
            self.assertEqual(registro["operacao"], "cancelar")
            self.assertEqual(registro["status_code"], 200)

    def test_grava_o_xml_enviado_sem_o_bloco_de_assinatura(self):
        xml_assinado = ('<DPS versao="1.02"><infDPS Id="DPS1"><tpAmb>2</tpAmb></infDPS>'
                         '<Signature xmlns="http://www.w3.org/2000/09/xmldsig#">'
                         '<SignedInfo>...</SignedInfo><SignatureValue>ASSINATURA-SECRETA</SignatureValue>'
                         '<KeyInfo><X509Certificate>CERTIFICADO-SECRETO</X509Certificate></KeyInfo>'
                         '</Signature></DPS>')
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
            transmissao.enviar(xml_assinado, sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            registro = json.loads(pathlib.Path(caminho).read_text(encoding="utf-8").strip())
            self.assertIn('versao="1.02"', registro["xml_requisicao"])
            self.assertIn("<tpAmb>2</tpAmb>", registro["xml_requisicao"])
            self.assertNotIn("ASSINATURA-SECRETA", registro["xml_requisicao"])
            self.assertNotIn("CERTIFICADO-SECRETO", registro["xml_requisicao"])
            self.assertNotIn("senha", json.dumps(registro).lower())

    def test_cancelar_tambem_grava_o_xml_sem_assinatura(self):
        xml_assinado = ('<pedRegEvento versao="1.02"><infPedReg Id="PRE1"/>'
                         '<ds:Signature xmlns:ds="http://www.w3.org/2000/09/xmldsig#">'
                         '<ds:KeyInfo><ds:X509Certificate>CERTIFICADO-SECRETO</ds:X509Certificate>'
                         '</ds:KeyInfo></ds:Signature></pedRegEvento>')
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            sessao = SessaoFalsa(Resposta(200, "{}"))
            transmissao.cancelar(xml_assinado, "chave-qualquer", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                  ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            registro = json.loads(pathlib.Path(caminho).read_text(encoding="utf-8").strip())
            self.assertIn('versao="1.02"', registro["xml_requisicao"])
            self.assertNotIn("CERTIFICADO-SECRETO", registro["xml_requisicao"])

    def test_duas_chamadas_acrescentam_duas_linhas(self):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = str(pathlib.Path(tmp) / "diagnostico.jsonl")
            sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
            transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                ambiente=transmissao.AMBIENTE_2, log_path=caminho)
            linhas = pathlib.Path(caminho).read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(linhas), 2)


class UrlFinalSwaggerOficialV2(unittest.TestCase):
    """Confirmado contra a Swagger oficial v2 (`sefin.nfse.gov.br/v2/docs`, `swagger.json`):
    `"host": "sefin.nfse.gov.br"`, `"basePath": "/v2/"`, path `/nfse` — a URL final do POST de
    envio tem que ser exatamente `https://sefin.nfse.gov.br/v2/nfse`, nunca `.../v2/nfse/nfse`
    (bug corrigido: `HOST_SEFIN_PRODUCAO_AMBIENTE2` tinha `/nfse` embutido e `enviar()` acrescentava
    outro `/nfse`)."""

    def test_host_producao_ambiente_2_bate_exatamente_com_host_basepath_da_swagger(self):
        self.assertEqual(transmissao.HOST_SEFIN_PRODUCAO_AMBIENTE2, "https://sefin.nfse.gov.br/v2")
        self.assertEqual(f"{transmissao.HOST_SEFIN_PRODUCAO_AMBIENTE2}/nfse", "https://sefin.nfse.gov.br/v2/nfse")

    def test_url_final_homologacao_ambiente_2_nao_duplica_nfse(self):
        sessao = SessaoFalsa(Resposta(201, _corpo_sucesso()))
        transmissao.enviar("<DPS/>", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO, ambiente=transmissao.AMBIENTE_2)
        url = sessao.chamadas[0]["url"]
        self.assertEqual(url, "https://sefin.producaorestrita.nfse.gov.br/API/v2/nfse")
        self.assertNotIn("/nfse/nfse", url)

    def test_url_final_consulta_por_chave_ambiente_2_nao_duplica_nfse(self):
        sessao = SessaoFalsa(Resposta(200, _corpo_sucesso()))
        transmissao.consultar_por_chave("chave-qualquer", sessao, tp_amb=transmissao.TP_AMB_HOMOLOGACAO,
                                         ambiente=transmissao.AMBIENTE_2)
        url = sessao.chamadas[0]["url"]
        self.assertEqual(url, "https://sefin.producaorestrita.nfse.gov.br/API/v2/nfse/chave-qualquer")
        self.assertNotIn("/nfse/nfse", url)

    def test_url_final_cancelar_ambiente_2_nao_duplica_nfse(self):
        sessao = SessaoFalsa(Resposta(200, "{}"))
        transmissao.cancelar("<pedRegEvento/>", "chave-qualquer", sessao,
                              tp_amb=transmissao.TP_AMB_HOMOLOGACAO, ambiente=transmissao.AMBIENTE_2)
        url = sessao.chamadas[0]["url"]
        self.assertEqual(url, "https://sefin.producaorestrita.nfse.gov.br/API/v2/nfse/chave-qualquer/eventos")
        self.assertNotIn("/nfse/nfse", url)


class MensagemProcessamentoSwaggerOficialV2(unittest.TestCase):
    """`MensagemProcessamento` na Swagger oficial v2 usa campos minúsculos `codigo`/`descricao`/
    `complemento` — não `Codigo`/`Descricao` maiúsculos (formato usado antes, sem confirmação
    oficial). `_mensagem_erro` precisa aceitar os dois."""

    def test_erro_lista_erros_em_minusculo_com_complemento(self):
        sessao = SessaoFalsa(Resposta(
            400, json.dumps({"erros": [{"codigo": "E1229", "descricao": "Xml não UTF-8.",
                                         "complemento": "byte inválido na posição 10"}]})))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("E1229", resultado.erro)
        self.assertIn("Xml não UTF-8.", resultado.erro)
        self.assertIn("byte inválido na posição 10", resultado.erro)

    def test_erro_lista_erros_em_minusculo_sem_complemento_nao_quebra(self):
        sessao = SessaoFalsa(Resposta(400, json.dumps({"erros": [{"codigo": "E0001", "descricao": "Falha."}]})))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertIn("E0001", resultado.erro)
        self.assertIn("Falha.", resultado.erro)

    def test_erro_maiusculo_antigo_continua_aceito(self):
        sessao = SessaoFalsa(Resposta(400, '{"erros": [{"Codigo": "E1229", "Descricao": "Xml não UTF-8."}]}'))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertIn("E1229", resultado.erro)
        self.assertIn("Xml não UTF-8.", resultado.erro)


class RespostaErroSingularResponseErro(unittest.TestCase):
    """`ResponseErro` na Swagger oficial v2 (usada por `GET /nfse/{chaveAcesso}`, `GET/HEAD
    /dps/{id}` e `POST /nfse/{chaveAcesso}/eventos`) traz `erro` no SINGULAR (um objeto), não
    `erros` em lista — só `NFSePostResponseErro` (erro do `POST /nfse`) usa lista."""

    def test_consultar_por_chave_le_erro_singular(self):
        sessao = SessaoFalsa(Resposta(
            400, json.dumps({"erro": {"codigo": "E0002", "descricao": "Chave inválida."}})))
        resultado = transmissao.consultar_por_chave("chave-invalida", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("E0002", resultado.erro)
        self.assertIn("Chave inválida.", resultado.erro)

    def test_cancelar_le_erro_singular_com_complemento(self):
        sessao = SessaoFalsa(Resposta(
            400, json.dumps({"erro": {"codigo": "E0003", "descricao": "Evento não permitido.",
                                       "complemento": "prazo expirado"}})))
        resultado = transmissao.cancelar("<pedRegEvento/>", "chave-qualquer", sessao)
        self.assertFalse(resultado.sucesso)
        self.assertIn("E0003", resultado.erro)
        self.assertIn("Evento não permitido.", resultado.erro)
        self.assertIn("prazo expirado", resultado.erro)


class AlertasDaRespostaDeSucesso(unittest.TestCase):
    """`NFSePostResponseSucesso` (resposta 201 do `POST /nfse`) traz um campo opcional `alertas`
    (lista de `MensagemProcessamento`) — avisos que não impedem a geração mas o Abner precisa ver."""

    def test_sem_alertas_fica_lista_vazia(self):
        sessao = SessaoFalsa(Resposta(201, _corpo_sucesso()))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertEqual(resultado.alertas, [])

    def test_com_alertas_aparecem_formatados_na_lista(self):
        b64 = base64.b64encode(gzip.compress(XML_NFSE_SUCESSO.encode("utf-8"))).decode("ascii")
        corpo = json.dumps({"nfseXmlGZipB64": b64,
                             "alertas": [{"codigo": "A001", "descricao": "Alíquota não usual.",
                                          "complemento": "confira o CNAE"}]})
        sessao = SessaoFalsa(Resposta(201, corpo))
        resultado = transmissao.enviar("<DPS/>", sessao)
        self.assertTrue(resultado.sucesso)
        self.assertEqual(len(resultado.alertas), 1)
        self.assertIn("A001", resultado.alertas[0])
        self.assertIn("Alíquota não usual.", resultado.alertas[0])
        self.assertIn("confira o CNAE", resultado.alertas[0])


if __name__ == "__main__":
    unittest.main()
