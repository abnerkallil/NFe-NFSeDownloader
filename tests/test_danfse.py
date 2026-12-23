"""Testes do módulo adge_nf/danfse.py (extração de campos do DANFSe, NT 008 v1.03.01
+ NT 007 v1.0). Usa XML real de produção (novembro/2026, mantido só localmente) para
o modelo Padrão e um XML
sintético (fixtures/nfse_especial_locacao_imovel.xml, baseado na NT 008 seção 3 +
NT 007 item 3a e no DANFSe real da nota 98) para o modelo Especial, já que nenhuma
amostra real do app tem o bloco IBSCBS preenchido ainda."""
import os
import unittest

from adge_nf import danfse

_AQUI = os.path.dirname(__file__)
_FIXTURES = os.path.join(_AQUI, "fixtures")


def _ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


class TestModeloDanfse(unittest.TestCase):
    def test_codigo_novo_fato_gerador_usa_especial(self):
        for codigo in danfse.CODIGOS_NOVOS_FATOS_GERADORES:
            self.assertEqual(danfse.modelo_danfse(codigo), "especial")

    def test_codigo_comum_usa_padrao(self):
        self.assertEqual(danfse.modelo_danfse("170601"), "padrao")
        self.assertEqual(danfse.modelo_danfse(""), "padrao")
        self.assertEqual(danfse.modelo_danfse(None), "padrao")

    def test_codigo_sem_pontos_do_xml_real_usa_especial(self):
        """Regressão: um XML real de locação de imóvel grava
        cTribNac sem pontuação ("990301"), diferente da notação com pontos da NT 007
        ("99.03.01") — as duas formas devem resolver para "especial"."""
        self.assertEqual(danfse.modelo_danfse("990301"), "especial")
        self.assertEqual(danfse.modelo_danfse("99.03.01"), "especial")
        self.assertEqual(
            danfse.descricao_novo_fato_gerador("990301"),
            danfse.descricao_novo_fato_gerador("99.03.01"),
        )


class TestExtracaoPadraoXmlReal(unittest.TestCase):
    """Contra as 14 NFS-e reais de produção (novembro/2026, Simples Nacional, sem
    IBSCBS) — confirma que a extração não quebra e que os campos obrigatórios saem
    preenchidos."""

    @classmethod
    def setUpClass(cls):
        padrao = os.path.join(_FIXTURES, "nfse_padrao_real_amostra.xml")
        if os.path.exists(padrao):
            cls.xmls = [_ler(padrao)]
        else:
            cls.xmls = []

    def test_amostra_padrao_incluida_no_projeto(self):
        if not self.xmls:
            self.skipTest("amostra real não disponível neste checkout (ver fixtures/)")
        for xml in self.xmls:
            campos = danfse.extrair_campos_danfse(xml)
            self.assertEqual(campos["modelo"], "padrao")
            self.assertEqual(len(campos["chave_acesso"]), 50)
            self.assertTrue(campos["chave_acesso"].isdigit())
            self.assertTrue(campos["prestador"]["nome"])
            self.assertTrue(campos["prestador"]["cnpj_cpf_nif"])
            self.assertIn(
                campos["url_qrcode"],
                [danfse.URL_CONSULTA_PUBLICA + campos["chave_acesso"]],
            )
            self.assertIsNone(campos["ibscbs"])
            suprimidos = danfse.blocos_suprimidos(campos)
            self.assertIn("ibscbs", suprimidos)


class TestExtracaoEspecialSintetico(unittest.TestCase):
    """XML sintético de locação de bem imóvel (cTribNac 99.03.01), conferido campo a
    campo contra um DANFSe real de locação de imóvel (dados anonimizados) e contra a
    NT 008 seção 3 / Anexo II."""

    @classmethod
    def setUpClass(cls):
        cls.xml = _ler(os.path.join(_FIXTURES, "nfse_especial_locacao_imovel.xml"))
        cls.campos = danfse.extrair_campos_danfse(cls.xml)

    def test_modelo_especial(self):
        self.assertEqual(self.campos["modelo"], "especial")
        self.assertEqual(
            self.campos["servico"]["descricao_novo_fato_gerador"],
            "Locação de Bens Imóveis",
        )

    def test_prestador_e_tomador(self):
        self.assertEqual(self.campos["prestador"]["nome"], "EMPRESA EXEMPLO LTDA")
        self.assertEqual(self.campos["prestador"]["indicador_municipal"], "000000012345678")
        self.assertEqual(self.campos["tomador"]["nome"], "TOMADOR DE TESTE")

    def test_bloco_ibscbs_presente(self):
        """Confirma a extração dos DOIS nós IBSCBS do XML real (infNFSe/IBSCBS =
        apurado; infDPS/IBSCBS = declarado)."""
        self.assertIsNotNone(self.campos["ibscbs"])
        ibscbs = self.campos["ibscbs"]
        self.assertEqual(ibscbs["cst_cclasstrib"], "200 / 200027")
        self.assertEqual(ibscbs["indicador_operacao"], "020101")
        self.assertEqual(ibscbs["municipio_incidencia_uf"], "São Paulo / SP")
        self.assertEqual(ibscbs["bc_apos_ajustes"], "551.86")
        self.assertEqual(ibscbs["ajustes_bc"], "652.52")
        self.assertEqual(ibscbs["reducao_aliquota_ibs_uf"], "70.00")
        self.assertEqual(ibscbs["reducao_aliquota_cbs"], "70.00")
        self.assertEqual(ibscbs["valor_total_apurado_ibs"], "0.17")
        self.assertEqual(ibscbs["valor_total_apurado_cbs"], "1.49")

    def test_bloco_imoveis_presente(self):
        self.assertEqual(len(self.campos["imoveis"]), 1)
        imovel = self.campos["imoveis"][0]
        self.assertEqual(imovel["valor_total_operacao_bem_imovel"], "1250.00")
        self.assertEqual(imovel["percentual_copropriedade"], "100.00")

    def test_bens_moveis_e_condominios_vazios_quando_ausentes(self):
        self.assertEqual(self.campos["bens_moveis"], [])
        self.assertIsNone(self.campos["condominios"])

    def test_supressao_indicador_municipal_no_especial(self):
        """Decisão do Abner (22/12/2026): seguir a NT 008 p.27 à risca — omitir a
        coluna "Indicador Municipal (Inscrição)" no DANFSe Especial, sem opção
        alternativa para reproduzir o que o PDF do portal mostrava."""
        suprimidos = danfse.blocos_suprimidos(self.campos)
        self.assertIn("indicador_municipal", suprimidos)

    def test_supressao_tributacao_municipal_no_especial(self):
        suprimidos = danfse.blocos_suprimidos(self.campos)
        self.assertIn("tributacao_municipal", suprimidos)
        self.assertIsNone(self.campos["tributacao_municipal"])

    def test_supressao_simples_nacional_nao_optante(self):
        suprimidos = danfse.blocos_suprimidos(self.campos)
        self.assertIn("simples_nacional", suprimidos)


if __name__ == "__main__":
    unittest.main()
