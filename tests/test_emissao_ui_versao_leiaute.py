"""Regressão do envio real rejeitado pela Sefin Nacional em 22/12/2026 (E1235: atributo `versao`
da DPS = "1.01", mas a empresa estava no Ambiente 2, que exige "1.02"). Causa: `DialogoEmissao.
_transmitir_um` e `DialogoHistoricoEmissao._cancelar` (`emissao_ui.py`) chamavam `dps.montar_xml`/
`eventos.montar_cancelamento_xml` sem o parâmetro `versao_leiaute`, então ele sempre ficava no
default "1.01" (`dps.VERSAO_LEIAUTE`/`eventos.VERSAO_LEIAUTE`) mesmo com a empresa configurada com
`emissao_cfg["versao_leiaute"] == "1.02"` (os dois campos continuam corretos e sincronizados em
`empresas.json` - conferido nos dados reais - o bug é só a UI nunca ler esse campo ao montar o XML).

Estes testes chamam os métodos da UI sem criar nenhuma janela Tk de verdade: constroem um objeto
qualquer com só os atributos que o método lê (`self.emissao_cfg`, `self.emp`, `self.store`) e
substituem por dublês as únicas partes que tocam widgets/rede (`DialogoConferenciaNota.perguntar`,
`ui.pedir_texto`/`ui.perguntar`, `core.sessao_com_certificado`) ou gravam no disco do app
(`historico.registrar`, `arquivo.salvar_xml_emitido`)."""
import datetime as dt
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf import emissao_ui
from adge_nf.emissao import config_schema as es, previa, transmissao
from adge_nf.emissao.lancamento import Lancamento

EMP = {"id": "emp1", "nome": "EMPRESA EXEMPLO LTDA", "cnpj": "12345678000190", "pfx": "x.pfx"}


def _empresa_emissao(**over):
    base = es.migrar({"regime": "presumido", "inscricao_municipal": "123456",
                       "municipio": "Londrina", "uf": "PR", "codigo_municipio_ibge": "4113700"})
    base.update(over)
    return base


def _perfil():
    p = es.perfil_padrao("Locação de imóvel")
    p.update({
        "ctn": "17.09.01 - Locação de bens móveis", "nbs": "110021000 - Locação residencial",
        "issqn": {"trib_issqn": 1, "tp_ret_issqn": 1},
        "pis_cofins": {"incluir": True, "cst_pis": "01", "cst_cofins": "01",
                        "aliquota_pis": 0.65, "aliquota_cofins": 3.0, "tp_ret_pis_cofins": 0},
        "descricao": {"modo": "fixo", "texto": "Aluguel de imóvel"},
    })
    return p


def _item(perfil_id: str):
    lanc = Lancamento(tomador_nome="Cliente Exemplo da Silva", tomador_documento="12345678901",
                       valor=1250.0, competencia="2026-12", data_prestacao="2026-12-05")
    return previa.ItemPrevia(lancamento=lanc, tomador=None, perfil_id=perfil_id)


class TransmitirUmUsaVersaoLeiauteDaEmpresa(unittest.TestCase):
    def setUp(self):
        self.tmp_pasta = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _transmitir_com(self, versao_leiaute: str, ambiente_tpamb: str = transmissao.TP_AMB_HOMOLOGACAO):
        perfil = _perfil()
        cfg = _empresa_emissao(versao_leiaute=versao_leiaute)
        cfg["perfis"] = [perfil]
        store = mock.MagicMock()
        store.pasta = self.tmp_pasta
        store.senha_da_empresa.return_value = "senha"
        fake = types.SimpleNamespace(
            emp=EMP, emissao_cfg=cfg, store=store,
            _status_transmissao={}, _atualizar_previa=lambda: None,
            _calibrador_lote=transmissao.CalibradorRelogioSefin(), _ultimo_dh_emi=None)
        fake._dh_emi_calculado = types.MethodType(emissao_ui.DialogoEmissao._dh_emi_calculado, fake)
        fake._montar_assinar_enviar = types.MethodType(emissao_ui.DialogoEmissao._montar_assinar_enviar, fake)
        item = _item(perfil["id"])
        xmls_gerados = []
        original = emissao_ui.dps.montar_xml

        def _espiao(*a, **k):
            xml = original(*a, **k)
            xmls_gerados.append(xml)
            return xml

        with mock.patch.object(emissao_ui.DialogoConferenciaNota, "perguntar", return_value=True), \
             mock.patch.object(emissao_ui.dps, "montar_xml", side_effect=_espiao), \
             mock.patch.object(emissao_ui.assinatura, "assinar_dps", side_effect=lambda xml, *a, **k: xml), \
             mock.patch.object(emissao_ui.transmissao, "enviar") as enviar_falso, \
             mock.patch.object(emissao_ui.historico, "registrar"), \
             mock.patch.object(emissao_ui.arquivo, "salvar_xml_emitido", return_value=("c.xml", "")):
            enviar_falso.return_value = transmissao.ResultadoTransmissao(sucesso=True, numero="1", chave="abc")
            emissao_ui.DialogoEmissao._transmitir_um(fake, item, sessao=mock.MagicMock(), ambiente=ambiente_tpamb)
        return xmls_gerados[0], enviar_falso

    def test_ambiente_2_gera_dps_versao_1_02(self):
        xml, _ = self._transmitir_com("1.02")
        self.assertIn('versao="1.02"', xml)

    def test_ambiente_1_continua_gerando_dps_versao_1_01(self):
        xml, _ = self._transmitir_com("1.01")
        self.assertIn('versao="1.01"', xml)
        self.assertNotIn('versao="1.02"', xml)

    def test_sempre_passa_log_path_dentro_da_pasta_logs_do_app(self):
        _, enviar_falso = self._transmitir_com("1.02")
        log_path = enviar_falso.call_args.kwargs["log_path"]
        self.assertEqual(pathlib.Path(log_path), self.tmp_pasta / "logs" / "transmissao.jsonl")
        self.assertTrue((self.tmp_pasta / "logs").is_dir())


class DhEmiComRecuoCalibracaoERetentativa(unittest.TestCase):
    """E0008 (22/12/2026): `dhEmi` agora é gerado por nota, no momento real do envio, com um
    recuo (`transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS`) pra cobrir o relógio do PC adiantado em
    relação ao da Sefin — proposta aprovada pelo Abner ("Pode implementar"). Cobre: recuo aplicado,
    ordem sempre crescente dentro de um lote, retentativa única com mais folga quando a Sefin ainda
    rejeita com E0008, e o lote simulado com várias notas + relógio adiantado."""

    def setUp(self):
        self.tmp_pasta = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _fake(self, cfg, perfil):
        store = mock.MagicMock()
        store.pasta = self.tmp_pasta
        store.senha_da_empresa.return_value = "senha"
        fake = types.SimpleNamespace(
            emp=EMP, emissao_cfg=cfg, store=store,
            _status_transmissao={}, _atualizar_previa=lambda: None,
            _calibrador_lote=transmissao.CalibradorRelogioSefin(), _ultimo_dh_emi=None)
        fake._dh_emi_calculado = types.MethodType(emissao_ui.DialogoEmissao._dh_emi_calculado, fake)
        fake._montar_assinar_enviar = types.MethodType(emissao_ui.DialogoEmissao._montar_assinar_enviar, fake)
        return fake, store

    def test_dhemi_sai_com_o_recuo_padrao_em_relacao_ao_agora(self):
        cfg = _empresa_emissao(versao_leiaute="1.01")
        perfil = _perfil()
        cfg["perfis"] = [perfil]
        fake, _ = self._fake(cfg, perfil)
        item = _item(perfil["id"])
        with mock.patch.object(emissao_ui.DialogoConferenciaNota, "perguntar", return_value=True), \
             mock.patch.object(emissao_ui.dps, "montar_xml", wraps=emissao_ui.dps.montar_xml) as montar_espiao, \
             mock.patch.object(emissao_ui.assinatura, "assinar_dps", side_effect=lambda xml, *a, **k: xml), \
             mock.patch.object(emissao_ui.transmissao, "enviar",
                                return_value=transmissao.ResultadoTransmissao(sucesso=True, numero="1", chave="abc")), \
             mock.patch.object(emissao_ui.historico, "registrar"), \
             mock.patch.object(emissao_ui.arquivo, "salvar_xml_emitido", return_value=("c.xml", "")):
            antes = dt.datetime.now().astimezone()
            emissao_ui.DialogoEmissao._transmitir_um(fake, item, sessao=mock.MagicMock(), ambiente=transmissao.TP_AMB_HOMOLOGACAO)
            depois = dt.datetime.now().astimezone()
            xml_usado = montar_espiao.call_args.kwargs["dh_emi"]
        recuo_medido = (antes - xml_usado).total_seconds()
        self.assertGreaterEqual(recuo_medido, transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS - 0.5)
        self.assertLessEqual(recuo_medido, transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS + 5)
        self.assertLessEqual(xml_usado, depois)  # nunca no futuro

    def test_dhemi_cresce_estritamente_entre_notas_do_mesmo_lote(self):
        cfg = _empresa_emissao(versao_leiaute="1.01")
        perfil = _perfil()
        cfg["perfis"] = [perfil]
        fake, _ = self._fake(cfg, perfil)
        # Mesmo clique (mesmo segundo) pras duas notas, simulando um lote rápido: o recuo fixo
        # sozinho geraria o mesmo dhEmi pras duas, por isso o ajuste de "sempre crescente".
        dh_clique = dt.datetime(2026, 12, 22, 12, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=-3)))
        primeiro = fake._dh_emi_calculado(dh_clique, transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS, None)
        segundo = fake._dh_emi_calculado(dh_clique, transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS, primeiro)
        self.assertGreater(segundo, primeiro)

    def test_lote_com_varias_notas_e_relogio_adiantado_usa_folga_maior_nas_seguintes(self):
        """Simula um lote de 3 notas: a 1ª resposta da Sefin revela que o PC está 400s adiantado
        (bem mais que o recuo padrão de 60s) — as próximas notas do mesmo lote devem usar essa
        folga maior, e nunca uma menor que a já vista."""
        cfg = _empresa_emissao(versao_leiaute="1.01")
        perfil = _perfil()
        cfg["perfis"] = [perfil]
        fake, _ = self._fake(cfg, perfil)
        servidor = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=400)
        corpo_atrasado = f'{{"dataHoraProcessamento": "{servidor.isoformat()}", "nfseXmlGZipB64": "", "chaveAcesso": "x"}}'

        class RespostaFalsa:
            status_code = 200
            text = corpo_atrasado
            headers = {}

            def json(self):
                import json as _json
                return _json.loads(self.text)

        itens = [_item(perfil["id"]) for _ in range(3)]
        dh_usados = []
        montar_original = emissao_ui.dps.montar_xml

        def _espiao(*a, **k):
            dh_usados.append(k["dh_emi"])
            return montar_original(*a, **k)

        with mock.patch.object(emissao_ui.DialogoConferenciaNota, "perguntar", return_value=True), \
             mock.patch.object(emissao_ui.dps, "montar_xml", side_effect=_espiao), \
             mock.patch.object(emissao_ui.assinatura, "assinar_dps", side_effect=lambda xml, *a, **k: xml), \
             mock.patch.object(emissao_ui.historico, "registrar"), \
             mock.patch.object(emissao_ui.arquivo, "salvar_xml_emitido", return_value=("c.xml", "")):
            sessao = mock.MagicMock()
            sessao.post.return_value = RespostaFalsa()
            for item in itens:
                emissao_ui.DialogoEmissao._transmitir_um(fake, item, sessao=sessao, ambiente=transmissao.TP_AMB_HOMOLOGACAO)
        self.assertEqual(len(dh_usados), 3)
        # 1ª nota: ainda sem calibração, recuo padrão (60s); depois da resposta (desvio de ~400s),
        # a margem pro resto do lote sobe bem acima do recuo padrão.
        self.assertGreater(fake._calibrador_lote.margem_segundos(), transmissao.RECUO_DHEMI_PADRAO_SEGUNDOS)
        # Ordem sempre crescente entre as notas do lote — mesmo quando a margem sobe tanto que,
        # isolada, geraria um dhEmi mais cedo que o da nota anterior (aqui o teste força isso, com
        # as 3 notas quase no mesmo instante): a regra de nunca regredir prevalece.
        self.assertGreater(dh_usados[1], dh_usados[0])
        self.assertGreater(dh_usados[2], dh_usados[1])
        agora = dt.datetime.now().astimezone()
        self.assertTrue(all(dh <= agora for dh in dh_usados))  # nunca no futuro

    def test_retentativa_unica_com_mais_folga_quando_sefin_ainda_rejeita_com_e0008(self):
        """Achado do Analista Revisor (22/12/2026): o clamp "sempre crescente" não pode valer entre
        a 1ª tentativa e a retentativa da MESMA nota, senão o recuo maior pedido na retentativa
        (300s) vira só ~1s a mais que o da 1ª tentativa (60s) — por isso o teste confere o `dhEmi`
        REAL gravado no XML de cada tentativa (não só o parâmetro de log `recuo_aplicado_segundos`,
        que por si só não pegava esse bug: o parâmetro ia certo, o `dhEmi` de fato usado é que
        ficava errado por causa do clamp)."""
        cfg = _empresa_emissao(versao_leiaute="1.01")
        perfil = _perfil()
        cfg["perfis"] = [perfil]
        fake, _ = self._fake(cfg, perfil)
        item = _item(perfil["id"])
        resultados = [
            transmissao.ResultadoTransmissao(sucesso=False, erro="HTTP 400 — E0008: data e hora de emissão..."),
            transmissao.ResultadoTransmissao(sucesso=True, numero="1", chave="abc"),
        ]
        recuos_usados = []
        dh_emis_usados = []
        montar_original = emissao_ui.dps.montar_xml

        def _espiao(*a, **k):
            dh_emis_usados.append(k["dh_emi"])
            return montar_original(*a, **k)

        with mock.patch.object(emissao_ui.DialogoConferenciaNota, "perguntar", return_value=True), \
             mock.patch.object(emissao_ui.dps, "montar_xml", side_effect=_espiao), \
             mock.patch.object(emissao_ui.assinatura, "assinar_dps", side_effect=lambda xml, *a, **k: xml), \
             mock.patch.object(emissao_ui.transmissao, "enviar", side_effect=resultados) as enviar_falso, \
             mock.patch.object(emissao_ui.historico, "registrar"), \
             mock.patch.object(emissao_ui.arquivo, "salvar_xml_emitido", return_value=("c.xml", "")):
            antes = dt.datetime.now().astimezone()
            emissao_ui.DialogoEmissao._transmitir_um(fake, item, sessao=mock.MagicMock(), ambiente=transmissao.TP_AMB_HOMOLOGACAO)
            for chamada in enviar_falso.call_args_list:
                recuos_usados.append(chamada.kwargs["recuo_aplicado_segundos"])
        self.assertEqual(enviar_falso.call_count, 2)  # uma retentativa só
        self.assertGreater(recuos_usados[1], recuos_usados[0])
        self.assertGreaterEqual(recuos_usados[1], transmissao.RECUO_DHEMI_RETENTATIVA_SEGUNDOS)
        self.assertEqual(len(dh_emis_usados), 2)
        # O dhEmi de fato gravado no XML da retentativa precisa refletir a folga maior (~300s antes
        # do clique), não ficar perto do recuo padrão (~60s) por causa do clamp "sempre crescente".
        recuo_real_retentativa = (antes - dh_emis_usados[1]).total_seconds()
        self.assertGreaterEqual(recuo_real_retentativa, transmissao.RECUO_DHEMI_RETENTATIVA_SEGUNDOS - 1)
        self.assertEqual(fake._status_transmissao[item.lancamento.id], (True, ""))  # nota foi salva como emitida

    def test_nao_retenta_de_novo_se_a_retentativa_tambem_falhar_com_e0008(self):
        cfg = _empresa_emissao(versao_leiaute="1.01")
        perfil = _perfil()
        cfg["perfis"] = [perfil]
        fake, _ = self._fake(cfg, perfil)
        item = _item(perfil["id"])
        falha_e0008 = transmissao.ResultadoTransmissao(sucesso=False, erro="HTTP 400 — E0008: ...")
        with mock.patch.object(emissao_ui.DialogoConferenciaNota, "perguntar", return_value=True), \
             mock.patch.object(emissao_ui.assinatura, "assinar_dps", side_effect=lambda xml, *a, **k: xml), \
             mock.patch.object(emissao_ui.transmissao, "enviar", return_value=falha_e0008) as enviar_falso, \
             mock.patch.object(emissao_ui.historico, "registrar"):
            emissao_ui.DialogoEmissao._transmitir_um(fake, item, sessao=mock.MagicMock(), ambiente=transmissao.TP_AMB_HOMOLOGACAO)
        self.assertEqual(enviar_falso.call_count, 2)  # só uma retentativa, nunca mais
        self.assertEqual(fake._status_transmissao[item.lancamento.id][0], False)


class CancelarUsaVersaoLeiauteDaEmpresa(unittest.TestCase):
    def setUp(self):
        self.tmp_pasta = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _cancelar_com(self, versao_leiaute: str):
        emp = dict(EMP, emissao={"versao_leiaute": versao_leiaute, "ambiente": "2" if versao_leiaute == "1.02" else "1"})
        registro = {"chave": "chave-123", "numero": 1}
        tv = mock.MagicMock()
        tv.selection.return_value = ("0",)
        store = mock.MagicMock()
        store.pasta = self.tmp_pasta
        fake = types.SimpleNamespace(emp=emp, store=store, tv=tv, _registros=[registro], _carregar=lambda: None)
        xmls_gerados = []
        original = emissao_ui.eventos.montar_cancelamento_xml

        def _espiao(*a, **k):
            xml = original(*a, **k)
            xmls_gerados.append(xml)
            return xml

        with mock.patch.object(emissao_ui.ui, "pedir_texto", side_effect=["Nota cancelada a pedido do cliente, erro de valor.", "Senha"]), \
             mock.patch.object(emissao_ui.ui, "perguntar", return_value=True), \
             mock.patch.object(emissao_ui.core, "sessao_com_certificado", return_value=mock.MagicMock()), \
             mock.patch.object(emissao_ui.eventos, "montar_cancelamento_xml", side_effect=_espiao), \
             mock.patch.object(emissao_ui.assinatura, "assinar_pedido_evento", side_effect=lambda xml, *a, **k: xml), \
             mock.patch.object(emissao_ui.transmissao, "cancelar") as cancelar_falso, \
             mock.patch.object(emissao_ui.historico, "registrar"), \
             mock.patch.object(emissao_ui.ui, "informar"):
            cancelar_falso.return_value = transmissao.ResultadoTransmissao(sucesso=True)
            fake.store.senha_da_empresa.return_value = None
            emissao_ui.DialogoHistoricoEmissao._cancelar(fake)
        return xmls_gerados[0], cancelar_falso

    def test_ambiente_2_gera_pedregevento_versao_1_02(self):
        xml, _ = self._cancelar_com("1.02")
        self.assertIn('versao="1.02"', xml)

    def test_ambiente_1_continua_gerando_pedregevento_versao_1_01(self):
        xml, _ = self._cancelar_com("1.01")
        self.assertIn('versao="1.01"', xml)
        self.assertNotIn('versao="1.02"', xml)

    def test_sempre_passa_log_path_dentro_da_pasta_logs_do_app(self):
        _, cancelar_falso = self._cancelar_com("1.02")
        log_path = cancelar_falso.call_args.kwargs["log_path"]
        self.assertEqual(pathlib.Path(log_path), self.tmp_pasta / "logs" / "transmissao.jsonl")


if __name__ == "__main__":
    unittest.main()
