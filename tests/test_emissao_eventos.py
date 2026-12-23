"""Valida o `<pedRegEvento>` de cancelamento (`eventos.montar_cancelamento_xml`) contra o XSD
oficial de produção restrita/homologação (`tests/fixtures/xsd_ibscbs/pedRegEvento_v1.01.xsd`) e,
no modo `"1.02"` (Etapa 6.2), contra `tests/fixtures/xsd_v102/pedRegEvento_v1.02.xsd`."""
import functools
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf.core import ErroAdge
from adge_nf.emissao import eventos

XSD_DIR = pathlib.Path(__file__).resolve().parent / "fixtures" / "xsd_ibscbs"
XSD_DIR_V102 = pathlib.Path(__file__).resolve().parent / "fixtures" / "xsd_v102"
CHAVE_VALIDA = "411370" + "12345678000195".zfill(14) + "0" * 30  # TSChaveNFSe: 6+14+30=50 dígitos
# TSChaveNFSe v1.02: [0-9]{9}[0-9A-Z]{14}[0-9]{22}[0-9A-Z]{4}[0-9] (G14) — com CNPJ alfanumérico (G16).
CHAVE_VALIDA_V102 = "411370123" + "12ABC34501DE35" + "0" * 22 + "AB12" + "3"


@functools.lru_cache(maxsize=1)
def _esquema_evento():
    from lxml import etree
    return etree.XMLSchema(etree.parse(str(XSD_DIR / "pedRegEvento_v1.01.xsd")))


@functools.lru_cache(maxsize=1)
def _esquema_evento_v102():
    from lxml import etree
    return etree.XMLSchema(etree.parse(str(XSD_DIR_V102 / "pedRegEvento_v1.02.xsd")))


def validar(xml: str):
    from lxml import etree
    doc = etree.fromstring(xml.encode("utf-8"))
    schema = _esquema_evento()
    return schema.validate(doc), schema.error_log


def validar_v102(xml: str):
    from lxml import etree
    doc = etree.fromstring(xml.encode("utf-8"))
    schema = _esquema_evento_v102()
    return schema.validate(doc), schema.error_log


class MontarCancelamento(unittest.TestCase):
    def test_cancelamento_valido_contra_o_xsd(self):
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA, documento_autor="12345678000195", motivo_codigo="1",
            motivo_texto="Nota emitida com valor errado por engano.")
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<cMotivo>1</cMotivo>", xml)
        self.assertIn("<xDesc>Cancelamento de NFS-e</xDesc>", xml)
        self.assertIn("<CNPJAutor>12345678000195</CNPJAutor>", xml)

    def test_autor_pessoa_fisica(self):
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA, documento_autor="123.456.789-01", motivo_codigo="2",
            motivo_texto="Serviço não foi prestado ao tomador.")
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CPFAutor>12345678901</CPFAutor>", xml)

    def test_motivo_codigo_invalido_levanta_erro(self):
        with self.assertRaises(ErroAdge):
            eventos.montar_cancelamento_xml(CHAVE_VALIDA, "12345678000195", "5", "Motivo qualquer bem explicado aqui.")

    def test_motivo_texto_curto_demais_levanta_erro(self):
        with self.assertRaises(ErroAdge):
            eventos.montar_cancelamento_xml(CHAVE_VALIDA, "12345678000195", "1", "curto")

    def test_documento_invalido_levanta_erro(self):
        with self.assertRaises(ErroAdge):
            eventos.montar_cancelamento_xml(CHAVE_VALIDA, "123", "1", "Motivo qualquer bem explicado aqui.")


class ModoLeiaute102(unittest.TestCase):
    """Etapa 6.2 — cancelamento no modo `"1.02"`. Modo `"1.01"` não muda (ver testes acima e
    `ParidadeModo101`)."""

    def test_cancelamento_valido_contra_o_xsd_v102(self):
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA_V102, documento_autor="12345678000195", motivo_codigo="1",
            motivo_texto="Nota emitida com valor errado por engano.", versao_leiaute="1.02")
        valido, erros = validar_v102(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn('versao="1.02"', xml)

    def test_id_pedregevt_e_pre_mais_chave_mais_codigo_evento(self):
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA_V102, documento_autor="12345678000195", motivo_codigo="1",
            motivo_texto="Nota emitida com valor errado por engano.", versao_leiaute="1.02")
        self.assertIn(f'Id="PRE{CHAVE_VALIDA_V102}101101"', xml)

    def test_cnpj_autor_alfanumerico_preserva_letras_no_modo_102(self):
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA_V102, documento_autor="12ABC34501DE35", motivo_codigo="1",
            motivo_texto="Nota emitida com valor errado por engano.", versao_leiaute="1.02")
        valido, erros = validar_v102(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CNPJAutor>12ABC34501DE35</CNPJAutor>", xml)

    def test_cpf_autor_continua_so_digitos_no_modo_102(self):
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA_V102, documento_autor="123.456.789-01", motivo_codigo="2",
            motivo_texto="Serviço não foi prestado ao tomador.", versao_leiaute="1.02")
        valido, erros = validar_v102(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CPFAutor>12345678901</CPFAutor>", xml)

    def test_cmotivo_e_xmotivo_identicos_ao_modo_101(self):
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA_V102, documento_autor="12345678000195", motivo_codigo="9",
            motivo_texto="Outros motivos detalhados aqui para o cancelamento.", versao_leiaute="1.02")
        valido, erros = validar_v102(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<cMotivo>9</cMotivo>", xml)
        self.assertIn("<xMotivo>Outros motivos detalhados aqui para o cancelamento.</xMotivo>", xml)
        self.assertIn("<xDesc>Cancelamento de NFS-e</xDesc>", xml)


class ParidadeModo101(unittest.TestCase):
    """Confirma que passar `versao_leiaute` explicitamente, ou não passar, gera o modo `"1.01"`
    byte a byte idêntico ao de antes da Etapa 6.2 (decisão do Abner: `_id_pedregevt` do modo 1.01
    não muda)."""

    def test_sem_versao_leiaute_e_identico_a_passar_101_explicito(self):
        kwargs = dict(documento_autor="12345678000195", motivo_codigo="1",
                       motivo_texto="Nota emitida com valor errado por engano.",
                       dh_evento=eventos.dt.datetime(2026, 12, 21, 10, 0, 0, tzinfo=eventos.dt.timezone.utc))
        xml_default = eventos.montar_cancelamento_xml(CHAVE_VALIDA, **kwargs)
        xml_101_explicito = eventos.montar_cancelamento_xml(CHAVE_VALIDA, versao_leiaute="1.01", **kwargs)
        self.assertEqual(xml_default, xml_101_explicito)
        valido, erros = validar(xml_default)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn('versao="1.01"', xml_default)
        self.assertIn("<CNPJAutor>12345678000195</CNPJAutor>", xml_default)

    def test_cnpj_autor_alfanumerico_tambem_preservado_no_modo_101(self):
        """G16 é regra da Receita Federal, não do Ambiente Nacional — vale em qualquer
        `versao_leiaute` (mesmo raciocínio da Etapa 2.5 em `dps.py`)."""
        xml = eventos.montar_cancelamento_xml(
            CHAVE_VALIDA, documento_autor="12ABC34501DE35", motivo_codigo="1",
            motivo_texto="Nota emitida com valor errado por engano.")
        valido, erros = validar(xml)
        self.assertTrue(valido, msg=str(erros))
        self.assertIn("<CNPJAutor>12ABC34501DE35</CNPJAutor>", xml)


if __name__ == "__main__":
    unittest.main()
