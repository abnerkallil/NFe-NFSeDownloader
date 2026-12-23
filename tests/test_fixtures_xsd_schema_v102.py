"""Etapa 1.2 do PLANO-ATUALIZACAO-FISCAL.md: `esquema_dps("1.02")` carrega o XSD oficial do
Ambiente 2 (`tests/fixtures/xsd_v102/DPS_v1.02.xsd`, G8: bug do `TSSerieDPS` já corrigido lá, sem
precisar do patch em memória que `esquema_dps("1.01")` ainda aplica). `dps_minima_v102.xml` é uma
DPS mínima, montada à mão a partir de um XML v1.01 já validado (`test_emissao_dps_xml.py`), só com
`finNFSe` (filho direto de `infDPS`, antes de `cLocEmi` — G2) e `indDest` (filho direto de `infDPS`,
depois de `toma` — G3) adicionados e `versao="1.02"` — achado extra nesta etapa, fora do gap list
original (G1-G24): em `TCCServ` (`tiposComplexos_v1.02.xsd`), `cNBS` vem ANTES de `xDescServ`
(v1.01 é o inverso, comentário em `dps.py:_sub(c_serv, "cNBS", ...)`) — fixture já reflete a ordem
nova; a implementação de `montar_xml` no modo "1.02" (Etapa 2.x) também vai precisar disso."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "fixtures"))

from lxml import etree
from xsd_schema import esquema_dps

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


class EsquemaDpsDual(unittest.TestCase):
    def test_esquema_101_continua_default_e_com_patch_da_serie(self):
        """`lru_cache` guarda por chamada (sem argumento != `versao="1.01"` explícito), não por
        valor resolvido — por isso não comparamos identidade, só que os dois aceitam a mesma série
        "quebrada" pelo XSD oficial (prova de que o patch do `TSSerieDPS` continua aplicado nos
        dois casos, sem precisar passar `versao`)."""
        from adge_nf.emissao.dps import montar_xml
        from test_emissao_dps_xml import EMPRESA, empresa_emissao, perfil_locacao
        from adge_nf.emissao import dps
        from adge_nf.emissao.lancamento import Lancamento
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=100.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = montar_xml(campos, serie="1", numero=1)
        doc = etree.fromstring(xml.encode("utf-8"))
        self.assertTrue(esquema_dps().validate(doc))
        self.assertTrue(esquema_dps("1.01").validate(doc))

    def test_esquema_102_valida_dps_minima_no_layout_novo(self):
        xml = (FIXTURES / "dps_minima_v102.xml").read_text(encoding="utf-8")
        doc = etree.fromstring(xml.encode("utf-8"))
        schema = esquema_dps("1.02")
        self.assertTrue(schema.validate(doc), msg=str(schema.error_log))

    def test_esquema_102_rejeita_dps_sem_findnfse_nem_inddest(self):
        """A mesma DPS, mas na posição v1.01 antiga (finNFSe/indDest de fora, como manda o layout
        1.01) tem que FALHAR contra o schema 1.02 — confirma que o teste anterior valida de
        verdade a posição nova, não só "o XML genérico passa"."""
        xml_v101 = (
            "<?xml version='1.0' encoding='UTF-8'?>"
            '<DPS xmlns="http://www.sped.fazenda.gov.br/nfse" versao="1.01">'
            '<infDPS Id="DPS411370021234567800019000001000000000000001">'
            "<tpAmb>2</tpAmb><dhEmi>2026-12-21T11:54:29-03:00</dhEmi>"
            "<verAplic>adge-nf-downloader</verAplic><serie>1</serie><nDPS>1</nDPS>"
            "<dCompet>2026-11-05</dCompet><tpEmit>1</tpEmit><cLocEmi>4113700</cLocEmi>"
            "<prest><CNPJ>12345678000190</CNPJ><IM>123456</IM>"
            "<regTrib><opSimpNac>1</opSimpNac><regEspTrib>0</regEspTrib></regTrib></prest>"
            "<toma><CPF>12345678901</CPF><xNome>Fulano de Tal</xNome></toma>"
            "<serv><locPrest><cLocPrestacao>4113700</cLocPrestacao></locPrest>"
            "<cServ><cTribNac>170901</cTribNac><cNBS>110021000</cNBS>"
            "<xDescServ>Serviço prestado</xDescServ></cServ></serv>"
            "<valores><vServPrest><vServ>1250.00</vServ></vServPrest>"
            "<trib><tribMun><tribISSQN>1</tribISSQN><tpRetISSQN>1</tpRetISSQN></tribMun>"
            "<totTrib><pTotTrib><pTotTribFed>11.33</pTotTribFed><pTotTribEst>0.00</pTotTribEst>"
            "<pTotTribMun>0.00</pTotTribMun></pTotTrib></totTrib></trib></valores>"
            "</infDPS></DPS>"
        )
        doc = etree.fromstring(xml_v101.encode("utf-8"))
        schema = esquema_dps("1.02")
        self.assertFalse(schema.validate(doc))

    def test_esquema_versao_desconhecida_levanta_erro_claro(self):
        with self.assertRaises(ValueError):
            esquema_dps("9.99")


if __name__ == "__main__":
    unittest.main()
