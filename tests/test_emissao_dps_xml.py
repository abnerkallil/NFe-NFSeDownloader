"""Valida de verdade o XML que `dps.montar_xml` gera contra o XSD oficial (`tests/fixtures/xsd/`,
ver README.md ali) — não só a leitura da planilha de leiaute. Casos cobertos: um perfil
(Lucro Presumido, piloto do fluxo ponta a ponta) e um caso MEI (PIS/COFINS proibido)."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "fixtures"))

from adge_nf.core import ErroAdge
from adge_nf.emissao import config_schema as es
from adge_nf.emissao import dps
from adge_nf.emissao.lancamento import Lancamento
from xsd_schema import esquema_dps

EMPRESA = {"nome": "EMPRESA EXEMPLO LTDA", "cnpj": "12.345.678/0001-90"}


def empresa_emissao(**over):
    base = es.migrar({"regime": "presumido", "inscricao_municipal": "123456",
                       "municipio": "Londrina", "uf": "PR", "codigo_municipio_ibge": "4113700"})
    base.update(over)
    return base


def perfil_locacao(**over):
    p = es.perfil_padrao("Locação de imóvel")
    p.update({
        "ctn": "17.09.01 - Locação de bens móveis", "nbs": "110021000 - Locação residencial",
        "issqn": {"trib_issqn": 1, "tp_ret_issqn": 1},
        "pis_cofins": {"incluir": True, "cst_pis": "01", "cst_cofins": "01",
                        "aliquota_pis": 0.65, "aliquota_cofins": 3.0, "tp_ret_pis_cofins": 0},
        "descricao": {"modo": "fixo", "texto": "Aluguel de imóvel"},
        "informacoes_complementares": "",
    })
    p.update(over)
    return p


def validar(xml: str, versao: str = "1.01"):
    from lxml import etree
    doc = etree.fromstring(xml.encode("utf-8"))
    schema = esquema_dps(versao)
    valido = schema.validate(doc)
    return valido, schema.error_log


class ValidacaoContraOXsdOficial(unittest.TestCase):
    def test_ferreira_maria_presumido_com_pis_cofins(self):
        empresa_emissao_fm = empresa_emissao()
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao_fm, perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=1)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))

    def test_mei_sem_pis_cofins(self):
        empresa_emissao_mei = empresa_emissao(regime="mei")
        lanc = Lancamento(tomador_nome="Cliente MEI", tomador_documento="12345678901",
                           valor=500.0, competencia="2026-11", data_prestacao="2026-11-10")
        campos = dps.montar_campos(EMPRESA, empresa_emissao_mei, perfil_locacao(), None, lanc)
        self.assertIsNone(campos["valores"]["pis_cofins"])
        xml = dps.montar_xml(campos, serie="1", numero=2)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))

    def test_totTrib_escolhe_a_opcao_certa_pelo_regime(self):
        """Rejeição real em produção (E0713, dados anonimizados): `trib/totTrib` é um
        choice, e quem NÃO é optante do Simples nem MEI (presumido/real) não pode usar `indTotTrib`
        nem `pTotTribSN` - só `pTotTrib`/`vTotTrib` (E0710/E0712/E0713). MEI continua em
        `indTotTrib` (permitido só pra ele)."""
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        xml_presumido = dps.montar_xml(
            dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc), serie="1", numero=28)
        valido, erros = validar(xml_presumido)
        self.assertTrue(valido, msg=str(erros))
        self.assertNotIn("<indTotTrib>", xml_presumido)
        self.assertIn("<pTotTrib><pTotTribFed>11.33</pTotTribFed>"
                       "<pTotTribEst>0.00</pTotTribEst><pTotTribMun>0.00</pTotTribMun></pTotTrib>",
                       xml_presumido)

        xml_mei = dps.montar_xml(
            dps.montar_campos(EMPRESA, empresa_emissao(regime="mei"), perfil_locacao(), None, lanc),
            serie="1", numero=29)
        valido, erros = validar(xml_mei)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<indTotTrib>0</indTotTrib>", xml_mei)
        self.assertNotIn("pTotTrib", xml_mei)

    def test_sem_inscricao_municipal_omite_a_tag_im(self):
        """IM é opcional (`prest/IM`, minOccurs="0", RN 201) — sem ela, a tag some do XML
        e a nota continua válida contra o XSD oficial."""
        empresa_emissao_sem_im = empresa_emissao(inscricao_municipal="")
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao_sem_im, perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=3)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertNotIn("<IM>", xml)

    def test_telefone_e_email_do_prestador(self):
        """E0121/E0128 proíbem só `xNome` e `end` do prestador quando ele é o emitente - telefone
        e e-mail continuam permitidos (confirmado comparando com uma nota real emitida manualmente
        pelo Abner no portal, que traz os dois)."""
        empresa_emissao_com_contato = empresa_emissao(telefone="(43) 99999-9999", email="contato@ferreiramaria.com.br")
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao_com_contato, perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=26)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<fone>43999999999</fone>", xml)
        self.assertIn("<email>contato@ferreiramaria.com.br</email>", xml)
        self.assertNotIn("EMPRESA EXEMPLO", xml)

    def test_sem_telefone_nem_email_omite_as_tags_do_prestador(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=27)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertNotIn("<fone>", xml)

    def test_obra_com_cobra_e_inscricao_imobiliaria(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           obra_codigo="CNO123456789", obra_inscricao_imobiliaria="IPTU-0001")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=19)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<cObra>CNO123456789</cObra>", xml)
        self.assertIn("<inscImobFisc>IPTU-0001</inscImobFisc>", xml)

    def test_obra_com_cib(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05", obra_cib="12345678")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=20)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<cCIB>12345678</cCIB>", xml)

    def test_sem_obra_omite_o_grupo(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=21)
        self.assertNotIn("<obra>", xml)

    def test_obra_com_endereco_nacional(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           obra_end_cep="86010000", obra_end_logradouro="Rua das Flores",
                           obra_end_numero="100", obra_end_bairro="Centro")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=24)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CEP>86010000</CEP>", xml)
        self.assertIn("<xBairro>Centro</xBairro>", xml)

    def test_obra_com_endereco_no_exterior(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           obra_end_logradouro="Main Street", obra_end_numero="42", obra_end_bairro="Downtown",
                           obra_end_postal_exterior="10001", obra_end_cidade_exterior="New York",
                           obra_end_estado_exterior="NY")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=25)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<cEndPost>10001</cEndPost>", xml)
        self.assertIn("<xCidade>New York</xCidade>", xml)

    def test_exportacao_com_moeda_estrangeira(self):
        """tpMoeda é o código NUMÉRICO de 3 dígitos da tabela do Banco Central (não o código ISO
        de letras) — "220" é o dólar americano nessa tabela."""
        lanc = Lancamento(tomador_nome="Cliente Estrangeiro", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           exportacao_moeda="220", exportacao_valor_moeda=250.0)
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=22)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<tpMoeda>220</tpMoeda>", xml)
        self.assertIn("<vServMoeda>250.00</vServMoeda>", xml)

    def test_sem_exportacao_omite_comext(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=23)
        self.assertNotIn("<comExt>", xml)

    def test_intermediario_do_servico(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           intermediario_nome="Plataforma XYZ", intermediario_documento="12345678000195")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=15)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<interm>", xml)
        self.assertIn("<xNome>Plataforma XYZ</xNome>", xml)

    def test_sem_intermediario_omite_o_grupo(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=16)
        self.assertNotIn("<interm>", xml)

    def test_substituicao_de_nfse(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           substituicao_chave="1" * 50, substituicao_motivo="99",
                           substituicao_motivo_texto="Corrigindo valor lançado errado na nota anterior")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=17)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn(f"<chSubstda>{'1' * 50}</chSubstda>", xml)
        self.assertIn("<cMotivo>99</cMotivo>", xml)

    def test_deducao_simples_de_base(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05", deducao_valor=100.0)
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=18)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<vDR>100.00</vDR>", xml)

    def test_tomador_estrangeiro_com_nif_e_endereco_exterior_completo(self):
        """E0242: tomador por NIF exige `toma/end/endExt` (país, código postal, cidade,
        estado/província) quando o prestador é CNPJ (sempre aqui)."""
        tomador = {"nif": "FR123456789", "endereco": {
            "pais": "FR", "codigo_postal": "75001", "cidade": "Paris", "estado_provincia": "Île-de-France",
            "logradouro": "Rue de Rivoli", "numero": "1",
        }}
        lanc = Lancamento(tomador_nome="Client Étranger", tomador_documento="", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), tomador, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=12)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<NIF>FR123456789</NIF>", xml)
        self.assertIn("<endExt><cPais>FR</cPais><cEndPost>75001</cEndPost><xCidade>Paris</xCidade>"
                      "<xEstProvReg>Île-de-France</xEstProvReg></endExt>", xml)
        self.assertIn("<xLgr>Rue de Rivoli</xLgr>", xml)

    def test_tomador_estrangeiro_com_nif_sem_endereco_exterior_bloqueia(self):
        """Sem o endereço no exterior completo, bloqueia em vez de mandar uma DPS que a Sefin
        recusa (E0242, achado na auditoria de 24/11)."""
        tomador = {"nif": "FR123456789"}
        lanc = Lancamento(tomador_nome="Client Étranger", tomador_documento="", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), tomador, lanc)
        with self.assertRaises(ErroAdge):
            dps.montar_xml(campos, serie="1", numero=12)

    def test_tomador_estrangeiro_sem_nif_com_motivo(self):
        tomador = {"motivo_sem_nif": "1"}
        lanc = Lancamento(tomador_nome="Client Étranger", tomador_documento="", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), tomador, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=13)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<cNaoNIF>1</cNaoNIF>", xml)

    def test_tomador_sem_documento_nif_ou_motivo_levanta_erro_claro(self):
        lanc = Lancamento(tomador_nome="Sem Identificação", tomador_documento="", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05")
        with self.assertRaises(ErroAdge):
            campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
            dps.montar_xml(campos, serie="1", numero=14)

    def test_desconto_incondicionado_e_condicionado(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           desconto_incondicionado=50.0, desconto_condicionado=20.0)
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=8)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<vDescIncond>50.00</vDescIncond>", xml)
        self.assertIn("<vDescCond>20.00</vDescCond>", xml)

    def test_sem_desconto_omite_o_grupo(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=9)
        self.assertNotIn("vDescCondIncond", xml)

    def test_retencao_de_cp_irrf_csll(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           retencao_cp=137.50, retencao_irrf=18.75, retencao_csll_outros=12.0)
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=10)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<vRetCP>137.50</vRetCP>", xml)
        self.assertIn("<vRetIRRF>18.75</vRetIRRF>", xml)
        self.assertIn("<vRetCSLL>12.00</vRetCSLL>", xml)

    def test_mei_nao_leva_retencao_de_cp_mesmo_se_informada(self):
        """tribFed inteiro é proibido pro MEI (RN 518) — a retenção de CP/IRRF/CSLL não pode
        montar esse grupo, mesmo que o lançamento (por engano) traga um valor."""
        lanc = Lancamento(tomador_nome="Cliente MEI", tomador_documento="12345678901", valor=500.0,
                           competencia="2026-11", data_prestacao="2026-11-10", retencao_cp=50.0)
        campos = dps.montar_campos(EMPRESA, empresa_emissao(regime="mei"), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=11)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertNotIn("tribFed", xml)

    def test_regime_especial_de_tributacao_entra_na_regtrib(self):
        """`prest/regTrib/regEspTrib` (TSRegEspTrib, 0-9) reflete o que foi cadastrado pra empresa,
        em vez de ficar sempre em "0" (nenhum)."""
        empresa_emissao_cooperativa = empresa_emissao(regime_especial_tributacao=1)
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao_cooperativa, perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=7)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<regEspTrib>1</regEspTrib>", xml)

    def test_telefone_e_email_do_tomador_quando_preenchidos(self):
        """`toma/fone`/`toma/email` (ambos opcionais no XSD, `TCInfoPessoa`) entram quando o
        tomador cadastrado tem telefone/e-mail."""
        tomador = {"telefone": "(43) 99999-9999", "email": "fulano@exemplo.com.br"}
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), tomador, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=5)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<fone>43999999999</fone>", xml)
        self.assertIn("<email>fulano@exemplo.com.br</email>", xml)

    def test_sem_telefone_e_email_omite_as_tags(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=6)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertNotIn("<fone>", xml)
        self.assertNotIn("<email>", xml)

    def test_endereco_do_tomador_entra_mas_o_do_prestador_nao(self):
        """`toma/end` (opcional no XSD) entra quando os dados existem — gap fechado pelo Dev A em
        v2/config-emissao (commit 36caf9b). `prest/end` NUNCA entra (rejeição real em produção,
        E0128, dados anonimizados): quando o emitente é o próprio prestador, o endereço
        dele não pode ir na DPS — só o do tomador, que o cadastro nacional não tem."""
        empresa_emissao_fm = empresa_emissao(
            endereco={"cep": "86050000", "logradouro": "Av. Higienópolis", "numero": "100",
                       "complemento": "Sala 2", "bairro": "Centro"})
        tomador = {"endereco": {"cep": "86010000", "logradouro": "Rua das Flores", "numero": "50",
                                 "bairro": "Centro", "codigo_municipio_ibge": "4113700"}}
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao_fm, perfil_locacao(), tomador, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=4)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertNotIn("Av. Higienópolis", xml)
        self.assertIn("<xLgr>Rua das Flores</xLgr>", xml)
        self.assertIn("<cLocPrestacao>4113700</cLocPrestacao>", xml)

    def test_sem_versao_leiaute_xml_identico_ao_de_antes(self):
        """Etapa 1.1 (PLANO-ATUALIZACAO-FISCAL.md): parametrizar `versao_leiaute` em `montar_xml`
        não pode mudar nada pra quem não passa o parâmetro — XML idêntico byte a byte."""
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml_sem_parametro = dps.montar_xml(campos, serie="1", numero=30)
        xml_com_101_explicito = dps.montar_xml(campos, serie="1", numero=30, versao_leiaute="1.01")
        self.assertEqual(xml_sem_parametro, xml_com_101_explicito)
        self.assertIn('versao="1.01"', xml_sem_parametro)

    def test_simples_sem_totTrib_levanta_erro_claro(self):
        from adge_nf.core import ErroAdge
        empresa_emissao_simples = empresa_emissao(regime="simples")
        perfil = perfil_locacao(pis_cofins={"incluir": False})
        lanc = Lancamento(tomador_nome="Cliente Simples", tomador_documento="12345678901",
                           valor=800.0, competencia="2026-11", data_prestacao="2026-11-12")
        campos = dps.montar_campos(EMPRESA, empresa_emissao_simples, perfil, None, lanc)
        with self.assertRaises(ErroAdge):
            dps.montar_xml(campos, serie="1", numero=3)


class TributosAproximadosPorPerfil(unittest.TestCase):
    """Pedido do Abner em 22/12/2026: Federal/Estadual/Municipal (`trib/totTrib/pTotTrib`, Lei
    12.741/2012) editáveis por perfil de serviço, com herança do padrão da empresa quando o perfil
    não tiver override (`es.percentuais_tributos_aproximados`, usado dentro de `dps.montar_campos`).
    NÃO CONFIRMADO em fonte oficial: nenhum manual da NFS-e Nacional fala em "por perfil" — é só uma
    forma de refletir presunções de lucro diferentes por tipo de serviço (Lei 9.249/1995 art. 15 §1º)
    dentro da mesma empresa."""

    def _lancamento(self, numero):
        return Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")

    def test_perfil_sem_override_herda_o_padrao_da_empresa(self):
        emp = empresa_emissao(percentual_tributos_federais=11.33, percentual_tributos_estaduais=1.5,
                               percentual_tributos_municipais=2.0)
        perfil = perfil_locacao()  # sem override: os 3 ficam None (es.perfil_padrao)
        campos = dps.montar_campos(EMPRESA, emp, perfil, None, self._lancamento(1))
        self.assertEqual(campos["prestador"]["percentual_tributos_federais"], 11.33)
        self.assertEqual(campos["prestador"]["percentual_tributos_estaduais"], 1.5)
        self.assertEqual(campos["prestador"]["percentual_tributos_municipais"], 2.0)
        xml = dps.montar_xml(campos, serie="1", numero=40)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<pTotTribFed>11.33</pTotTribFed><pTotTribEst>1.50</pTotTribEst>"
                       "<pTotTribMun>2.00</pTotTribMun>", xml)

    def test_perfil_com_override_total_ignora_o_padrao_da_empresa(self):
        emp = empresa_emissao(percentual_tributos_federais=11.33, percentual_tributos_estaduais=0.0,
                               percentual_tributos_municipais=0.0)
        perfil = perfil_locacao(percentual_tributos_federais=4.80, percentual_tributos_estaduais=3.0,
                                 percentual_tributos_municipais=1.0)
        campos = dps.montar_campos(EMPRESA, emp, perfil, None, self._lancamento(2))
        self.assertEqual(campos["prestador"]["percentual_tributos_federais"], 4.80)
        self.assertEqual(campos["prestador"]["percentual_tributos_estaduais"], 3.0)
        self.assertEqual(campos["prestador"]["percentual_tributos_municipais"], 1.0)

    def test_perfil_com_override_parcial_so_substitui_o_campo_preenchido(self):
        """Override parcial (ex.: só Federal) — os outros 2 continuam herdando da empresa."""
        emp = empresa_emissao(percentual_tributos_federais=11.33, percentual_tributos_estaduais=1.5,
                               percentual_tributos_municipais=2.0)
        perfil = perfil_locacao(percentual_tributos_federais=16.0)
        campos = dps.montar_campos(EMPRESA, emp, perfil, None, self._lancamento(3))
        self.assertEqual(campos["prestador"]["percentual_tributos_federais"], 16.0)
        self.assertEqual(campos["prestador"]["percentual_tributos_estaduais"], 1.5)
        self.assertEqual(campos["prestador"]["percentual_tributos_municipais"], 2.0)

    def test_resolver_isolado_sem_empresa_nem_perfil(self):
        self.assertEqual(es.percentuais_tributos_aproximados({}, es.perfil_padrao()),
                          {"percentual_tributos_federais": 0.0, "percentual_tributos_estaduais": 0.0,
                           "percentual_tributos_municipais": 0.0})

    def test_validacao_aceita_em_branco_e_a_faixa_0_a_100(self):
        """`es.validar_percentual_tributo_aproximado` é a trava 0-100% usada tanto no padrão da
        empresa quanto no override por perfil (ui_configuracao.py), pedido do Analista em
        22/12/2026 — igual à alíquota de PIS/COFINS (E0686/E0692)."""
        es.validar_percentual_tributo_aproximado("percentual_tributos_federais", None)  # não levanta
        es.validar_percentual_tributo_aproximado("percentual_tributos_federais", 0.0)
        es.validar_percentual_tributo_aproximado("percentual_tributos_federais", 100.0)

    def test_validacao_rejeita_negativo(self):
        with self.assertRaises(ValueError) as cm:
            es.validar_percentual_tributo_aproximado("percentual_tributos_estaduais", -0.01)
        self.assertIn("Estadual", str(cm.exception))
        self.assertIn("entre 0% e 100%", str(cm.exception))

    def test_validacao_rejeita_acima_de_100(self):
        with self.assertRaises(ValueError) as cm:
            es.validar_percentual_tributo_aproximado("percentual_tributos_municipais", 100.01)
        self.assertIn("Municipal", str(cm.exception))


class ModoLeiaute102(unittest.TestCase):
    """Etapas 2.1, 2.2, 2.3, 2.6 do PLANO-ATUALIZACAO-FISCAL.md: `versao_leiaute="1.02"` muda a
    posição de `finNFSe` (G2), `indDest`/`dest` (G3) e `CST`/`cClassTrib` (G17) dentro do XML,
    sem IBS/CBS e com IBS/CBS; o modo "1.01" (default) continua intocado (ver os outros testes
    desta classe e de `test_emissao_ibscbs.py`)."""

    def test_versao_e_posicao_do_finnfse_sem_ibscbs(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=31, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn('versao="1.02"', xml)
        # finNFSe entre tpEmit e cLocEmi, filho direto de infDPS (G2) — e só uma vez (não duplicado
        # dentro de IBSCBS, que nem existe aqui).
        self.assertIn("<tpEmit>1</tpEmit><finNFSe>0</finNFSe><cLocEmi>", xml)
        self.assertEqual(xml.count("<finNFSe>"), 1)
        # indDest sempre presente (G3), mesmo sem IBS/CBS — logo depois de </toma>.
        self.assertIn("</toma><indDest>0</indDest><serv>", xml)
        self.assertNotIn("<dest>", xml)

    def test_modo_101_continua_sem_finnfse_nem_inddest_fora_do_ibscbs(self):
        """Mesma nota, sem passar `versao_leiaute` (default "1.01") — nada do G2/G3 aparece fora
        de `IBSCBS`, e como não há IBS/CBS aqui, `IBSCBS` nem existe."""
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=32)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertNotIn("<finNFSe>", xml)
        self.assertNotIn("<indDest>", xml)

    def test_ibscbs_com_ind_dest_1_e_dest_fora_do_grupo_no_modo_102(self):
        """G3: `ibscbs_ind_dest="1"` com destinatário diferente do tomador — no modo 1.02, `dest`
        vira filho direto de `infDPS` (não de `IBSCBS`); CST/cClassTrib (G17) viram filhos diretos
        de `trib`, sem `gIBSCBS` (não há crédito presumido/tributação regular/diferimento)."""
        lanc = Lancamento(
            tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
            competencia="2026-11", data_prestacao="2026-11-05",
            incluir_ibscbs=True, ibscbs_c_ind_op="020101", ibscbs_cst="000", ibscbs_cclasstrib="000001",
            ibscbs_ind_dest="1", ibscbs_dest_documento="98765432000121", ibscbs_dest_nome="Outra Empresa LTDA")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=33, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("</toma><indDest>1</indDest><dest><CNPJ>98765432000121</CNPJ>"
                       "<xNome>Outra Empresa LTDA</xNome></dest><serv>", xml)
        self.assertNotIn("<IBSCBS><indDest>", xml)
        self.assertNotIn("<IBSCBS><dest>", xml)
        self.assertIn("<trib><CST>000</CST><cClassTrib>000001</cClassTrib></trib>", xml)
        self.assertNotIn("<gIBSCBS>", xml)

    def test_ibscbs_com_credito_presumido_mantem_gibscbs_no_modo_102(self):
        lanc = Lancamento(
            tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
            competencia="2026-11", data_prestacao="2026-11-05",
            incluir_ibscbs=True, ibscbs_c_ind_op="020101", ibscbs_cst="000", ibscbs_cclasstrib="000001",
            ibscbs_c_cred_pres="01")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=34, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<trib><CST>000</CST><cClassTrib>000001</cClassTrib>"
                       "<gIBSCBS><cCredPres>01</cCredPres></gIBSCBS></trib>", xml)

    def test_deducao_simples_vira_vajustebc_issqn_no_modo_102(self):
        """Etapa 3.1 (G5): no modo 1.02, `vDedRed` é substituído por `vAjusteBC/vAjusteBCISSQN`
        (decisão da Etapa 3.0 — percentual/valor padrão, sem o subgrupo `documentos`)."""
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05", deducao_valor=100.0)
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=41, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<vAjusteBC><vAjusteBCISSQN>100.00</vAjusteBCISSQN></vAjusteBC>", xml)
        self.assertNotIn("<vDedRed>", xml)

    def test_deducao_simples_continua_vdedred_no_modo_101(self):
        """Modo 1.01 (default) não muda: continua gerando `vDedRed/vDR` como antes."""
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05", deducao_valor=100.0)
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=42)
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<vDR>100.00</vDR>", xml)
        self.assertNotIn("<vAjusteBC>", xml)

    def test_prestador_cnpj_alfanumerico_preservado_no_cnpj_e_no_id(self):
        """G15/G16: CNPJ alfanumérico da Receita Federal (exemplo oficial "12ABC34501DE35") não pode
        ser reduzido a dígitos — nem no `prest/CNPJ` nem no `Id` de `infDPS` (regra de negócio 139)."""
        empresa = dict(EMPRESA, cnpj="12ABC34501DE35")
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(empresa, empresa_emissao(), perfil_locacao(), None, lanc)
        self.assertEqual(campos["prestador"]["cnpj"], "12ABC34501DE35")
        xml = dps.montar_xml(campos, serie="1", numero=37, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CNPJ>12ABC34501DE35</CNPJ>", xml)
        # Id = "DPS" + cLocEmi(7) + tipo(1, "2"=CNPJ) + Inscrição Federal(14, com letras) + ...
        self.assertIn('Id="DPS4113700212ABC34501DE35', xml)

    def test_tomador_cnpj_alfanumerico_preservado_modo_102(self):
        # E0235: tomador com CNPJ precisa de endereço nacional completo.
        tomador = {"endereco": {"cep": "86010000", "logradouro": "Rua das Flores", "numero": "50",
                                 "bairro": "Centro", "codigo_municipio_ibge": "4113700"}}
        lanc = Lancamento(tomador_nome="Cliente Alfanumérico LTDA", tomador_documento="12ABC34501DE35",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        self.assertEqual(lanc.tomador_documento, "12ABC34501DE35")
        self.assertEqual(lanc.tipo_documento, "cnpj")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), tomador, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=38, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CNPJ>12ABC34501DE35</CNPJ>", xml)

    def test_intermediario_cnpj_alfanumerico_preservado_modo_102(self):
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           intermediario_nome="Plataforma XYZ", intermediario_documento="12ABC34501DE35")
        self.assertEqual(lanc.intermediario_documento, "12ABC34501DE35")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=39, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<interm><CNPJ>12ABC34501DE35</CNPJ>", xml)

    def test_destinatario_ibscbs_com_cnpj_alfanumerico_modo_102(self):
        lanc = Lancamento(
            tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1250.0,
            competencia="2026-11", data_prestacao="2026-11-05",
            incluir_ibscbs=True, ibscbs_c_ind_op="020101", ibscbs_cst="000", ibscbs_cclasstrib="000001",
            ibscbs_ind_dest="1", ibscbs_dest_documento="12ABC34501DE35", ibscbs_dest_nome="Outra Empresa LTDA")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=40, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<dest><CNPJ>12ABC34501DE35</CNPJ>", xml)

    def test_cpf_do_tomador_continua_so_digitos_sem_mudanca(self):
        """CPF não muda no leiaute v1.02 — a normalização nova (`_doc_cnpj_cpf`) não pode alterar
        um CPF que já era só dígitos."""
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="123.456.789-01",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        self.assertEqual(lanc.tomador_documento, "12345678901")
        self.assertEqual(lanc.tipo_documento, "cpf")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml = dps.montar_xml(campos, serie="1", numero=41, versao_leiaute="1.02")
        valido, erros = validar(xml, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CPF>12345678901</CPF>", xml)

    def test_cnbs_antes_de_xdescserv_no_modo_102(self):
        """Achado extra da Etapa 1.2 (fora do gap list original): em `TCCServ` do XSD v1.02,
        `cNBS` vem ANTES de `xDescServ` — o inverso do modo 1.01."""
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901",
                           valor=1250.0, competencia="2026-11", data_prestacao="2026-11-05")
        campos = dps.montar_campos(EMPRESA, empresa_emissao(), perfil_locacao(), None, lanc)
        xml_102 = dps.montar_xml(campos, serie="1", numero=35, versao_leiaute="1.02")
        valido, erros = validar(xml_102, versao="1.02")
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<cNBS>110021000</cNBS><xDescServ>", xml_102)

        xml_101 = dps.montar_xml(campos, serie="1", numero=36)
        valido, erros = validar(xml_101)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<xDescServ>", xml_101)
        self.assertIn("</xDescServ><cNBS>110021000</cNBS>", xml_101)


if __name__ == "__main__":
    unittest.main()
