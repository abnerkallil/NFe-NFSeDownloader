"""Testa as partes de `scripts/testar_ambiente2_producao_restrita.py` que não precisam de
certificado real nem de rede (Etapa 5.1 — teste manual do Abner em produção restrita, decisão
dele de rodar fora da tela, sem botão novo em `emissao_ui.py`)."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf.core import ErroAdge
from adge_nf.emissao import config_schema as es, transmissao
from scripts.testar_ambiente2_producao_restrita import (
    AMBIENTE_FIXO, TP_AMB_FIXO, localizar_empresa, montar_dps_teste,
)


class TravaDeSeguranca(unittest.TestCase):
    def test_tp_amb_fixo_e_sempre_homologacao(self):
        """Nunca pode virar produção real — é uma constante do script, não lê nenhuma config."""
        self.assertEqual(TP_AMB_FIXO, transmissao.TP_AMB_HOMOLOGACAO)

    def test_ambiente_fixo_e_ambiente_2(self):
        self.assertEqual(AMBIENTE_FIXO, transmissao.AMBIENTE_2)


class LocalizarEmpresa(unittest.TestCase):
    class _StoreFalso:
        def __init__(self, empresas):
            self.dados = {"empresas": empresas}

    def test_acha_por_nome_parcial_sem_case(self):
        store = self._StoreFalso([{"nome": "Empresa Exemplo Holding"}, {"nome": "Outra Empresa"}])
        achada = localizar_empresa(store, "empresa exemplo")
        self.assertEqual(achada["nome"], "Empresa Exemplo Holding")

    def test_nao_acha_devolve_none(self):
        store = self._StoreFalso([{"nome": "Outra Empresa"}])
        self.assertIsNone(localizar_empresa(store, "Empresa Exemplo"))


def _config_valida_para_teste() -> dict:
    cfg = es.configuracao_padrao()
    cfg.update({
        "ambiente": "2", "versao_leiaute": "1.02", "codigo_municipio_ibge": "4113700",
        "municipio": "Londrina", "uf": "PR",
        "endereco": {"cep": "86000000", "logradouro": "Rua Teste", "numero": "1",
                     "complemento": "", "bairro": "Centro"},
        "simples": {"aliquota_mes": 0.06},
    })
    cfg["perfis"][0].update({"ctn": "0107", "nbs": "110021000"})
    return cfg


class MontarDpsTeste(unittest.TestCase):
    def test_monta_xml_no_leiaute_102_em_homologacao(self):
        emp = {"nome": "Empresa Exemplo", "cnpj": "11222333000181", "pfx": "", "emissao": _config_valida_para_teste()}
        xml, cfg = montar_dps_teste(emp)
        self.assertIn('versao="1.02"', xml)
        self.assertIn("<tpAmb>2</tpAmb>", xml)
        self.assertEqual(cfg["ambiente"], "2")

    def test_sem_perfil_configurado_levanta_erro_claro(self):
        cfg = _config_valida_para_teste()
        cfg["perfis"] = []
        cfg["perfil_padrao_id"] = None
        emp = {"nome": "Empresa Exemplo", "cnpj": "11222333000181", "pfx": "", "emissao": cfg}
        with self.assertRaises(ErroAdge):
            montar_dps_teste(emp)

    def test_tomador_de_teste_e_claramente_marcado(self):
        emp = {"nome": "Empresa Exemplo", "cnpj": "11222333000181", "pfx": "", "emissao": _config_valida_para_teste()}
        xml, _ = montar_dps_teste(emp)
        self.assertIn("NAO E NOTA REAL", xml)


if __name__ == "__main__":
    unittest.main()
