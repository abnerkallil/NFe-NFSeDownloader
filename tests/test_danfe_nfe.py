"""Testes do modulo adge_nf.danfe_nfe.

Usa apenas uma NF-e fictícia (fixture sintetica abaixo) - nunca dados reais
de cliente, conforme a regra do projeto.
"""
import unittest

from adge_nf import danfe_nfe as dn

XML_FICTICIO = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe Id="NFe35200714200166000187550010000000046089213716" versao="4.00">
      <ide>
        <cUF>35</cUF>
        <natOp>Venda</natOp>
        <mod>55</mod>
        <serie>1</serie>
        <nNF>4</nNF>
        <dhEmi>2026-12-01T10:00:00-03:00</dhEmi>
        <tpNF>1</tpNF>
      </ide>
      <emit>
        <CNPJ>14200166000187</CNPJ>
        <xNome>Empresa Emitente Teste LTDA</xNome>
        <enderEmit>
          <xLgr>Rua Teste</xLgr>
          <nro>100</nro>
          <xBairro>Centro</xBairro>
          <xMun>Sao Paulo</xMun>
          <UF>SP</UF>
          <CEP>01000000</CEP>
        </enderEmit>
        <IE>123456789</IE>
        <CRT>3</CRT>
      </emit>
      <dest>
        <CNPJ>99999999000191</CNPJ>
        <xNome>Destinatario Teste</xNome>
        <enderDest>
          <xLgr>Avenida Teste</xLgr>
          <nro>200</nro>
          <xBairro>Jardim</xBairro>
          <xMun>Campinas</xMun>
          <UF>SP</UF>
          <CEP>13000000</CEP>
        </enderDest>
        <IE>987654321</IE>
      </dest>
      <det nItem="1">
        <prod>
          <cProd>ITEM01</cProd>
          <xProd>Produto de teste</xProd>
          <NCM>12345678</NCM>
          <CFOP>5102</CFOP>
          <uCom>UN</uCom>
          <qCom>2.0000</qCom>
          <vUnCom>10.0000000000</vUnCom>
          <vProd>20.00</vProd>
        </prod>
        <imposto>
          <ICMS>
            <ICMS00>
              <orig>0</orig>
              <CST>00</CST>
              <modBC>3</modBC>
              <vBC>20.00</vBC>
              <pICMS>18.00</pICMS>
              <vICMS>3.60</vICMS>
            </ICMS00>
          </ICMS>
          <IPI>
            <IPITrib>
              <CST>50</CST>
              <vIPI>0.00</vIPI>
            </IPITrib>
          </IPI>
          <IBSCBS>
            <CST>000</CST>
            <cClassTrib>000001</cClassTrib>
            <gIBSCBS>
              <vBC>20.00</vBC>
              <gIBSUF>
                <pIBSUF>0.10</pIBSUF>
                <vIBSUF>0.02</vIBSUF>
              </gIBSUF>
              <gIBSMun>
                <pIBSMun>0.05</pIBSMun>
                <vIBSMun>0.01</vIBSMun>
              </gIBSMun>
              <gCBS>
                <pCBS>0.90</pCBS>
                <vCBS>0.18</vCBS>
              </gCBS>
            </gIBSCBS>
          </IBSCBS>
        </imposto>
      </det>
      <total>
        <ICMSTot>
          <vBC>20.00</vBC>
          <vICMS>3.60</vICMS>
          <vBCST>0.00</vBCST>
          <vST>0.00</vST>
          <vProd>20.00</vProd>
          <vFrete>0.00</vFrete>
          <vSeg>0.00</vSeg>
          <vDesc>0.00</vDesc>
          <vII>0.00</vII>
          <vIPI>0.00</vIPI>
          <vPIS>0.00</vPIS>
          <vCOFINS>0.00</vCOFINS>
          <vOutro>0.00</vOutro>
          <vNF>20.00</vNF>
        </ICMSTot>
      </total>
      <IBSCBSSelTot>
        <gSel>
          <vBCIS>0.00</vBCIS>
          <vIS>0.00</vIS>
        </gSel>
        <vBCIBSCBS>20.00</vBCIBSCBS>
        <gIBS>
          <gIBSUFTot>
            <vIBSUF>0.02</vIBSUF>
          </gIBSUFTot>
          <gIBSMunTot>
            <vIBSMun>0.01</vIBSMun>
          </gIBSMunTot>
          <vIBSTot>0.03</vIBSTot>
        </gIBS>
        <gCBS>
          <vCBS>0.18</vCBS>
        </gCBS>
        <gMono>
          <vTotIBSMono>0.00</vTotIBSMono>
          <vTotCBSMono>0.00</vTotCBSMono>
          <vTotNF>20.21</vTotNF>
        </gMono>
      </IBSCBSSelTot>
      <infAdic>
        <infCpl>Observacao de teste</infCpl>
      </infAdic>
    </infNFe>
  </NFe>
  <protNFe>
    <infProt>
      <nProt>135260000000001</nProt>
      <dhRecbto>2026-12-01T10:01:00-03:00</dhRecbto>
    </infProt>
  </protNFe>
</nfeProc>
"""

CHAVE_VALIDA = "35200714200166000187550010000000046089213716"


class TestChaveAcesso(unittest.TestCase):
    def test_dv_exemplo_manual(self):
        # Exemplo numerico do proprio Anexo II (secao do codigo de barras):
        # chave ficticia "09758364" usada para DV de barras (modulo 103), nao
        # e um teste de chave completa; aqui validamos o modulo 11 com uma
        # chave real valida conhecida (DV = ultimo digito).
        chave_43 = CHAVE_VALIDA[:43]
        dv_esperado = int(CHAVE_VALIDA[43])
        self.assertEqual(dn.digito_verificador_chave(chave_43), dv_esperado)

    def test_validar_chave_valida(self):
        self.assertTrue(dn.validar_chave_acesso(CHAVE_VALIDA))

    def test_validar_chave_invalida(self):
        chave_errada = CHAVE_VALIDA[:-1] + ("0" if CHAVE_VALIDA[-1] != "0" else "1")
        self.assertFalse(dn.validar_chave_acesso(chave_errada))

    def test_validar_chave_tamanho_errado(self):
        self.assertFalse(dn.validar_chave_acesso("123"))


class TestCodigoBarras(unittest.TestCase):
    def test_gera_desenho_para_chave_valida(self):
        barra = dn.desenhar_codigo_barras_chave(CHAVE_VALIDA)
        self.assertTrue(hasattr(barra, "drawOn"))

    def test_recusa_chave_invalida(self):
        with self.assertRaises(dn.ErroDanfe):
            dn.desenhar_codigo_barras_chave("0000000000000000000000000000000000000000")

    def test_subset_c_e_dv_modulo_103_exemplo_anexo_ii(self):
        # Exemplo do Anexo II: chave ficticia "09758364" -> DV=48 (modulo 103).
        from reportlab.graphics.barcode.code128 import Code128
        barra = Code128("09758364")
        barra.validate()
        codigos = barra.encode()
        self.assertEqual(codigos[0], 105)  # START_C
        self.assertEqual(codigos[-2], 48)  # digito verificador (exemplo do Anexo II)


class TestParserXml(unittest.TestCase):
    def setUp(self):
        self.dados = dn.ler_danfe_de_xml(XML_FICTICIO)

    def test_identificacao(self):
        self.assertEqual(self.dados.chave, CHAVE_VALIDA)
        self.assertEqual(self.dados.numero, "4")
        self.assertEqual(self.dados.serie, "1")
        self.assertEqual(self.dados.natureza, "Venda")

    def test_emitente(self):
        self.assertEqual(self.dados.emitente.doc, "14200166000187")
        self.assertEqual(self.dados.emitente.xNome, "Empresa Emitente Teste LTDA")
        self.assertEqual(self.dados.emitente.CRT, "3")
        self.assertEqual(self.dados.emitente.endereco.xMun, "Sao Paulo")

    def test_destinatario(self):
        self.assertEqual(self.dados.destinatario.doc, "99999999000191")
        self.assertEqual(self.dados.destinatario.endereco.UF, "SP")

    def test_itens(self):
        self.assertEqual(len(self.dados.itens), 1)
        item = self.dados.itens[0]
        self.assertEqual(item.cProd, "ITEM01")
        self.assertEqual(item.CST_ICMS, "00")
        self.assertEqual(item.vICMS, "3.60")
        self.assertEqual(item.CST_IPI, "50")

    def test_item_grupo_ibscbs(self):
        """Grupo UB/IBSCBS por item (NT 2025.002-RTC): det/imposto/IBSCBS/gIBSCBS."""
        item = self.dados.itens[0]
        self.assertEqual(item.IBSCBS_CST, "000")
        self.assertEqual(item.IBSCBS_cClassTrib, "000001")
        self.assertEqual(item.IBSCBS_vBC, "20.00")
        self.assertEqual(item.IBSCBS_pIBSUF, "0.10")
        self.assertEqual(item.IBSCBS_vIBSUF, "0.02")
        self.assertEqual(item.IBSCBS_pIBSMun, "0.05")
        self.assertEqual(item.IBSCBS_vIBSMun, "0.01")
        self.assertEqual(item.IBSCBS_pCBS, "0.90")
        self.assertEqual(item.IBSCBS_vCBS, "0.18")

    def test_totais_legados(self):
        self.assertEqual(self.dados.totais.vNF, "20.00")
        self.assertEqual(self.dados.totais.vICMS, "3.60")

    def test_totais_ibscbsseltot(self):
        """Bloco de totais IBSCBSSelTot (NT 2025.002-RTC), nao mais campos soltos em ICMSTot."""
        t = self.dados.totais
        self.assertEqual(t.vBCIS, "0.00")
        self.assertEqual(t.vIS, "0.00")
        self.assertEqual(t.vBCIBSCBS, "20.00")
        self.assertEqual(t.vIBSUF, "0.02")
        self.assertEqual(t.vIBSMun, "0.01")
        self.assertEqual(t.vIBSTot, "0.03")
        self.assertEqual(t.vCBS, "0.18")
        self.assertEqual(t.vTotIBSMono, "0.00")
        self.assertEqual(t.vTotCBSMono, "0.00")
        self.assertEqual(t.vTotNF_ibscbs, "20.21")

    def test_sem_ibscbsseltot_nao_quebra(self):
        """XML sem o bloco novo (NF-e anterior a NT 2025.002) deve continuar funcionando."""
        xml_sem_ibscbs = XML_FICTICIO.replace(
            XML_FICTICIO[XML_FICTICIO.index("<IBSCBSSelTot>"):XML_FICTICIO.index("</IBSCBSSelTot>") + len("</IBSCBSSelTot>")],
            "")
        dados = dn.ler_danfe_de_xml(xml_sem_ibscbs)
        self.assertEqual(dados.totais.vNF, "20.00")
        self.assertEqual(dados.totais.vIBSUF, "")

    def test_totais_estrutura_v1_60_istot_ibscbstot(self):
        """NT 2025.002-RTC v1.60 (dez/2026): IBSCBSSelTot foi dividido em
        ISTot(W31) + IBSCBSTot(W34), ambos filhos de <total> (W01), e vTotNF
        foi renomeado para vNFTot (tambem filho direto de <total>).
        Confirmado por leitura integral do PDF oficial (p.36-37/89-90).
        """
        bloco_v100 = XML_FICTICIO[
            XML_FICTICIO.index("<IBSCBSSelTot>"):
            XML_FICTICIO.index("</IBSCBSSelTot>") + len("</IBSCBSSelTot>")
        ]
        bloco_v160 = """<ISTot>
        <vIS>0.00</vIS>
      </ISTot>
      <IBSCBSTot>
        <vBCIBSCBS>20.00</vBCIBSCBS>
        <gIBS>
          <gIBSUF>
            <vIBSUF>0.02</vIBSUF>
          </gIBSUF>
          <gIBSMun>
            <vIBSMun>0.01</vIBSMun>
          </gIBSMun>
          <vIBS>0.03</vIBS>
        </gIBS>
        <gCBS>
          <vCBS>0.18</vCBS>
        </gCBS>
        <gMono>
          <vIBSMono>0.00</vIBSMono>
          <vCBSMono>0.00</vCBSMono>
          <vIBSMonoReten>0.00</vIBSMonoReten>
          <vCBSMonoReten>0.00</vCBSMonoReten>
          <vIBSMonoRet>0.00</vIBSMonoRet>
          <vCBSMonoRet>0.00</vCBSMonoRet>
        </gMono>
        <gEstornoCred>
          <vIBSEstCred>0.00</vIBSEstCred>
          <vCBSEstCred>0.00</vCBSEstCred>
        </gEstornoCred>
      </IBSCBSTot>"""
        # vTotNF (dentro de <total>, grupo ICMSTot) nao existe na v1.60: o
        # total geral passa a ser vNFTot, filho direto de <total>, fora do
        # ICMSTot e fora do IBSCBSTot.
        fechamento_total = "</ICMSTot>\n      </total>"
        novo_fechamento = (
            "</ICMSTot>\n        "
            + bloco_v160.replace("\n", "\n        ")
            + "\n        <vNFTot>20.21</vNFTot>\n      </total>"
        )
        xml_v160 = XML_FICTICIO.replace(bloco_v100, "").replace(
            fechamento_total, novo_fechamento
        )
        dados = dn.ler_danfe_de_xml(xml_v160)
        t = dados.totais
        self.assertEqual(t.vIS, "0.00")
        self.assertEqual(t.vBCIS, "")  # nao existe mais nesse nivel na v1.60
        self.assertEqual(t.vBCIBSCBS, "20.00")
        self.assertEqual(t.vIBSUF, "0.02")
        self.assertEqual(t.vIBSMun, "0.01")
        self.assertEqual(t.vIBSTot, "0.03")
        self.assertEqual(t.vCBS, "0.18")
        self.assertEqual(t.vTotIBSMono, "0.00")
        self.assertEqual(t.vTotCBSMono, "0.00")
        self.assertEqual(t.vIBSMonoReten, "0.00")
        self.assertEqual(t.vCBSMonoReten, "0.00")
        self.assertEqual(t.vIBSMonoRet, "0.00")
        self.assertEqual(t.vCBSMonoRet, "0.00")
        self.assertEqual(t.vIBSEstCred, "0.00")
        self.assertEqual(t.vCBSEstCred, "0.00")
        self.assertEqual(t.vTotNF_ibscbs, "20.21")

    def test_protocolo(self):
        self.assertEqual(self.dados.nProt, "135260000000001")
        self.assertEqual(self.dados.dh_recbto, "2026-12-01T10:01:00-03:00")

    def test_inf_cpl(self):
        self.assertEqual(self.dados.inf_cpl, "Observacao de teste")

    def test_xml_sem_infnfe_lanca_erro(self):
        with self.assertRaises(dn.ErroDanfe):
            dn.ler_danfe_de_xml("<raiz/>")

    def test_xml_invalido_lanca_erro(self):
        with self.assertRaises(dn.ErroDanfe):
            dn.ler_danfe_de_xml("<nao fechado")


class TestGeracaoPdf(unittest.TestCase):
    def test_gera_pdf_valido(self):
        dados = dn.ler_danfe_de_xml(XML_FICTICIO)
        pdf_bytes = dn.gerar_pdf_danfe(dados)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 500)

    def test_pdf_contem_texto_esperado(self):
        import pdfplumber
        import io as _io

        dados = dn.ler_danfe_de_xml(XML_FICTICIO)
        pdf_bytes = dn.gerar_pdf_danfe(dados)
        with pdfplumber.open(_io.BytesIO(pdf_bytes)) as pdf:
            texto = "\n".join(p.extract_text() or "" for p in pdf.pages)
        self.assertIn("DANFE", texto)
        self.assertIn(CHAVE_VALIDA, texto)
        self.assertIn("Empresa Emitente Teste LTDA", texto)
        self.assertIn("Produto de teste", texto)


if __name__ == "__main__":
    unittest.main()
