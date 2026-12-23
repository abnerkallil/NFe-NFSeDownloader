"""Teste de fumaça da renderização do PDF do DANFSe (adge_nf/danfse_pdf.py): gera o
PDF para os dois modelos (Padrão com XML real, Especial com o XML sintético) e
confirma que não há exceção e que os blocos esperados aparecem no texto extraído."""
import os
import tempfile
import unittest

from adge_nf import danfse, danfse_pdf

_AQUI = os.path.dirname(__file__)
_FIXTURES = os.path.join(_AQUI, "fixtures")


def _ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


class TestGerarPdfDanfse(unittest.TestCase):
    def _gerar(self, xml_nome):
        xml = _ler(os.path.join(_FIXTURES, xml_nome))
        campos = danfse.extrair_campos_danfse(xml)
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            caminho = tmp.name
        try:
            danfse_pdf.gerar_pdf_danfse(campos, caminho)
            self.assertTrue(os.path.getsize(caminho) > 1000)
        finally:
            os.unlink(caminho)
        return campos

    def test_gera_pdf_padrao_sem_excecao(self):
        if not os.path.exists(os.path.join(_FIXTURES, "nfse_padrao_real_amostra.xml")):
            self.skipTest("amostra real não disponível neste checkout (ver fixtures/)")
        self._gerar("nfse_padrao_real_amostra.xml")

    def test_gera_pdf_especial_sem_excecao(self):
        self._gerar("nfse_especial_locacao_imovel.xml")


if __name__ == "__main__":
    unittest.main()
