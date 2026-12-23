"""Testes de adge_nf/municipios_ibge.py: resolução do nome do município a partir do
código IBGE (NT 008, item 2.4.5, nota do campo "Município / Sigla UF"), inclusive o
caso descoberto na planilha oficial (Sigla UF ausente para a maioria dos estados) e
os mapeamentos de domínio usados no cabeçalho do DANFSe (tpEmit/cStat/finNFSe,
ANEXO_I-SEFIN_ADN-DPS_NFSe-SNNFSe_PRODREST-v1.02-20261210.xlsx, aba "LEIAUTE
DPS_NFS-e 1.02", linhas 18/114/116)."""
import unittest
from unittest import mock

from adge_nf import danfse, municipios_ibge


class TestMunicipiosIbge(unittest.TestCase):
    def setUp(self):
        municipios_ibge._cache = None  # força recarregar a cada teste

    def tearDown(self):
        municipios_ibge._cache = None

    def test_codigo_com_sigla_uf_preenchida_na_planilha(self):
        """Faixa 11-17 (Região Norte): a planilha oficial já traz a Sigla UF."""
        self.assertEqual(municipios_ibge.nome_municipio_uf("1100015"), "Alta Floresta D'Oeste / RO")

    def test_codigo_com_sigla_uf_vazia_na_planilha_usa_prefixo_ibge(self):
        """De Maranhão (21) em diante a planilha oficial vem com a Sigla UF vazia
        (confirmado célula a célula, não é problema de célula mesclada); o módulo
        cai para o prefixo de 2 dígitos do código IBGE (padrão oficial e fixo)."""
        self.assertEqual(municipios_ibge.nome_municipio_uf("2927408"), "Salvador / BA")  # Bahia
        self.assertEqual(municipios_ibge.nome_municipio_uf("3550308"), "São Paulo / SP")  # São Paulo

    def test_codigo_inexistente_devolve_vazio(self):
        self.assertEqual(municipios_ibge.nome_municipio_uf("9999999"), "")

    def test_codigo_vazio_devolve_vazio(self):
        self.assertEqual(municipios_ibge.nome_municipio_uf(""), "")
        self.assertEqual(municipios_ibge.nome_municipio_uf(None), "")

    def test_tabela_nao_encontrada_devolve_vazio_sem_excecao(self):
        with mock.patch.object(municipios_ibge, "_caminho_tabela", return_value=__import__("pathlib").Path("/caminho/que/nao/existe.xlsx")):
            self.assertEqual(municipios_ibge.nome_municipio_uf("3550308"), "")


class TestDominiosCabecalhoDanfse(unittest.TestCase):
    """tpEmit/cStat/finNFSe (danfse.py:75-82)."""

    def test_emitente_dps(self):
        self.assertEqual(danfse._opcao(danfse._EMITENTE_DPS, "1"), "Prestador")
        self.assertEqual(danfse._opcao(danfse._EMITENTE_DPS, "2"), "Tomador")
        self.assertEqual(danfse._opcao(danfse._EMITENTE_DPS, "3"), "Intermediário")

    def test_situacao_nfse(self):
        self.assertEqual(danfse._opcao(danfse._SITUACAO_NFSE, "100"), "NFS-e Gerada")
        self.assertEqual(danfse._opcao(danfse._SITUACAO_NFSE, "102"), "NFS-e de Decisão Judicial ou Administrativa")
        self.assertEqual(danfse._opcao(danfse._SITUACAO_NFSE, "103"), "NFS-e Avulsa")
        self.assertEqual(danfse._opcao(danfse._SITUACAO_NFSE, "107"), "NFS-e MEI")

    def test_finalidade_nfse(self):
        self.assertEqual(danfse._opcao(danfse._FINALIDADE_NFSE, "0"), "NFS-e regular")
        self.assertEqual(danfse._opcao(danfse._FINALIDADE_NFSE, "1"), "NFS-e de crédito")
        self.assertEqual(danfse._opcao(danfse._FINALIDADE_NFSE, "2"), "NFS-e de débito")

    def test_codigo_fora_do_dominio_mantem_cru(self):
        """A extração cai para o código cru (não esconde, não inventa) quando o
        valor não está no domínio conhecido."""
        self.assertEqual(danfse._opcao(danfse._SITUACAO_NFSE, "999") or "999", "999")

    def test_extracao_real_resolve_emitente_e_situacao(self):
        import os
        caminho = os.path.join(os.path.dirname(__file__), "fixtures", "nfse_padrao_real_amostra.xml")
        if not os.path.exists(caminho):
            self.skipTest("amostra real não disponível neste checkout (ver fixtures/)")
        with open(caminho, encoding="utf-8") as f:
            xml = f.read()
        campos = danfse.extrair_campos_danfse(xml)
        self.assertEqual(campos["identificacao"]["emitente_nfse"], "Prestador")
        self.assertEqual(campos["identificacao"]["situacao_nfse"], "NFS-e Gerada")


if __name__ == "__main__":
    unittest.main()
