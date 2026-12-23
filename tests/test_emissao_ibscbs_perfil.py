"""Etapa 4.2 do PLANO-ATUALIZACAO-FISCAL.md: IBS/CBS configurado por perfil de serviço
(`perfil["ibscbs"]`), com `config_schema.aplicar_ibscbs_padrao()` preenchendo o `Lancamento`
quando ele não traz nada preenchido (caso de planilha/documento do cliente).

Etapa 4.4: os dados do IMÓVEL em si (município, inscrição, CIB, copropriedade, endereço) saíram do
perfil e passaram a vir do cadastro do tomador casado (`aplicar_imovel_do_tomador`) — cada imóvel é
um cadastro de tomador próprio."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf.emissao import config_schema as es
from adge_nf.emissao import previa
from adge_nf.emissao.lancamento import Lancamento

PERFIL_LOCACAO = {
    "id": "residencial", "nome": "Locação residencial", "ativo": True,
    "ibscbs": {
        **es.ibscbs_padrao(),
        "incluir": True,
        "cclasstrib": "200027 - Operações de locação, cessão onerosa e arrendamento de bens imóveis",
        "imovel": True,
    },
}
PERFIL_SEM_IBSCBS = {"id": "generico", "nome": "Serviço genérico", "ativo": True, "ibscbs": es.ibscbs_padrao()}

TOMADOR_IMOVEL = {
    **es.tomador_padrao("Cliente Exemplo - Rua Exemplo"),
    "id": "t1", "documento": "12345678900", "perfil_id": "residencial",
    "endereco": {**es.endereco_padrao(), "logradouro": "Rua Exemplo", "numero": "338",
                 "bairro": "Bairro Exemplo", "municipio": "Curitiba", "uf": "PR",
                 "codigo_municipio_ibge": "4106902"},
    "imovel": {"inscricao_imobiliaria": "12345", "cib": "", "copropriedade": 100.0},
}


class IbscbsPadrao(unittest.TestCase):
    def test_desligado_por_padrao(self):
        self.assertFalse(es.ibscbs_padrao()["incluir"])

    def test_perfil_padrao_tem_ibscbs(self):
        self.assertIn("ibscbs", es.perfil_padrao())

    def test_ibscbs_padrao_nao_tem_mais_campos_de_imovel(self):
        """Etapa 4.4: os campos que variavam por imóvel saíram do perfil."""
        ib = es.ibscbs_padrao()
        for campo in ("imovel_mun", "imovel_cop", "imovel_valor", "unid_insc", "unid_cib",
                      "unid_cep", "unid_log", "unid_num", "unid_compl", "unid_bairro",
                      "ajustes", "bens_moveis"):
            self.assertNotIn(campo, ib)

    def test_migrar_preenche_ibscbs_em_perfil_antigo_sem_quebrar_o_resto(self):
        bruto = {"perfis": [{"id": "x", "nome": "Antigo", "ctn": "010101"}]}
        cfg = es.migrar(bruto)
        self.assertEqual(cfg["perfis"][0]["ctn"], "010101")
        self.assertEqual(cfg["perfis"][0]["ibscbs"], es.ibscbs_padrao())

    def test_migrar_nao_altera_perfil_ja_configurado(self):
        bruto = {"perfis": [dict(PERFIL_LOCACAO)]}
        cfg = es.migrar(bruto)
        self.assertEqual(cfg["perfis"][0]["ibscbs"]["cclasstrib"], PERFIL_LOCACAO["ibscbs"]["cclasstrib"])

    def test_migrar_preenche_imovel_em_tomador_antigo_sem_o_campo(self):
        bruto = {"tomadores": [{"id": "t9", "nome": "Antigo"}]}
        cfg = es.migrar(bruto)
        self.assertEqual(cfg["tomadores"][0]["imovel"], es.imovel_padrao())


class CopiarIbscbs(unittest.TestCase):
    def test_copia_independente(self):
        copia = es.copiar_ibscbs(PERFIL_LOCACAO["ibscbs"])
        copia["cclasstrib"] = "999999 - outra coisa"
        self.assertEqual(PERFIL_LOCACAO["ibscbs"]["cclasstrib"], "200027 - Operações de locação, cessão onerosa e arrendamento de bens imóveis")

    def test_copia_de_vazio_devolve_padrao(self):
        self.assertEqual(es.copiar_ibscbs(None), es.ibscbs_padrao())


class AplicarIbscbsPadrao(unittest.TestCase):
    def test_sem_perfil_nao_faz_nada(self):
        lanc = Lancamento(tomador_nome="A", valor=100.0, competencia="2026-12")
        es.aplicar_ibscbs_padrao(lanc, None)
        self.assertFalse(lanc.incluir_ibscbs)

    def test_perfil_sem_ibscbs_nao_faz_nada(self):
        lanc = Lancamento(tomador_nome="A", valor=100.0, competencia="2026-12")
        es.aplicar_ibscbs_padrao(lanc, PERFIL_SEM_IBSCBS)
        self.assertFalse(lanc.incluir_ibscbs)

    def test_preenche_classificacao_mas_nao_dados_de_imovel(self):
        """`aplicar_ibscbs_padrao` só cuida do geral (Etapa 4.4); o imóvel vem à parte do tomador."""
        lanc = Lancamento(tomador_nome="A", valor=1500.0, competencia="2026-12")
        es.aplicar_ibscbs_padrao(lanc, PERFIL_LOCACAO)
        self.assertTrue(lanc.incluir_ibscbs)
        self.assertEqual(lanc.ibscbs_cclasstrib, "200027")
        self.assertTrue(lanc.ibscbs_cst)
        self.assertEqual(lanc.ibscbs_c_ind_op, "020101")
        self.assertFalse(lanc.ibscbs_imovel_cmun)
        self.assertFalse(lanc.ibscbs_unidades_imobiliarias)

    def test_nunca_sobrescreve_lancamento_ja_preenchido(self):
        lanc = Lancamento(tomador_nome="A", valor=1500.0, competencia="2026-12",
                          incluir_ibscbs=True, ibscbs_cclasstrib="000000")
        es.aplicar_ibscbs_padrao(lanc, PERFIL_LOCACAO)
        self.assertEqual(lanc.ibscbs_cclasstrib, "000000")

    def test_cclasstrib_invalido_no_perfil_nao_quebra(self):
        perfil = {**PERFIL_LOCACAO, "ibscbs": {**PERFIL_LOCACAO["ibscbs"], "cclasstrib": "999999 - não existe"}}
        lanc = Lancamento(tomador_nome="A", valor=100.0, competencia="2026-12")
        es.aplicar_ibscbs_padrao(lanc, perfil)
        self.assertFalse(lanc.incluir_ibscbs)

    def test_vtotoper_vem_do_valor_da_nota_quando_imovel_ligado(self):
        """Depois de um E0937 real (dados anonimizados): o "valor total
        da operação" (gLocacao/vTotOper) é o valor da própria nota - nunca um campo à parte."""
        lanc = Lancamento(tomador_nome="A", valor=1800.0, competencia="2026-12")
        es.aplicar_ibscbs_padrao(lanc, PERFIL_LOCACAO)
        self.assertEqual(lanc.ibscbs_imovel_vtotoper, 1800.0)

    def test_vtotoper_nao_mexe_quando_perfil_nao_e_de_imovel(self):
        perfil = {**PERFIL_SEM_IBSCBS, "ibscbs": {**es.ibscbs_padrao(), "incluir": True,
                                                   "cclasstrib": "200027 - Operações de locação, cessão onerosa e arrendamento de bens imóveis"}}
        lanc = Lancamento(tomador_nome="A", valor=1800.0, competencia="2026-12")
        es.aplicar_ibscbs_padrao(lanc, perfil)
        self.assertEqual(lanc.ibscbs_imovel_vtotoper, 0.0)

    def test_vtotoper_ja_preenchido_nao_e_sobrescrito(self):
        lanc = Lancamento(tomador_nome="A", valor=1800.0, competencia="2026-12",
                          ibscbs_imovel_vtotoper=2500.0)
        es.aplicar_ibscbs_padrao(lanc, PERFIL_LOCACAO)
        self.assertEqual(lanc.ibscbs_imovel_vtotoper, 2500.0)


class AplicarImovelDoTomador(unittest.TestCase):
    """Etapa 4.4: os dados do imóvel (município, inscrição, CIB, copropriedade, endereço) vêm do
    cadastro do tomador casado, não mais do perfil."""

    def test_sem_operacao_de_imovel_nao_faz_nada(self):
        lanc = Lancamento(tomador_nome="A", valor=100.0, competencia="2026-12")
        es.aplicar_imovel_do_tomador(lanc, TOMADOR_IMOVEL)
        self.assertFalse(lanc.ibscbs_imovel_cmun)

    def test_sem_tomador_nao_faz_nada(self):
        lanc = Lancamento(tomador_nome="A", valor=100.0, competencia="2026-12", ibscbs_c_ind_op="020101")
        es.aplicar_imovel_do_tomador(lanc, None)
        self.assertFalse(lanc.ibscbs_imovel_cmun)

    def test_preenche_do_cadastro_do_tomador(self):
        lanc = Lancamento(tomador_nome="A", valor=1500.0, competencia="2026-12", ibscbs_c_ind_op="020101")
        es.aplicar_imovel_do_tomador(lanc, TOMADOR_IMOVEL)
        self.assertEqual(lanc.ibscbs_imovel_cmun, "4106902")
        self.assertEqual(lanc.ibscbs_imovel_pcopropriedade, 100.0)
        self.assertEqual(len(lanc.ibscbs_unidades_imobiliarias), 1)
        unidade = lanc.ibscbs_unidades_imobiliarias[0]
        self.assertEqual(unidade["inscimobfisc"], "12345")
        self.assertEqual(unidade["endereco"]["logradouro"], "Rua Exemplo")
        self.assertEqual(unidade["endereco"]["numero"], "338")

    def test_nunca_sobrescreve_lancamento_ja_preenchido(self):
        lanc = Lancamento(tomador_nome="A", valor=1500.0, competencia="2026-12",
                          ibscbs_c_ind_op="020101", ibscbs_imovel_cmun="9999999")
        es.aplicar_imovel_do_tomador(lanc, TOMADOR_IMOVEL)
        self.assertEqual(lanc.ibscbs_imovel_cmun, "9999999")


class PreviaHerdaIbscbsDoPerfilETomador(unittest.TestCase):
    EMPRESA = {
        "perfis": [PERFIL_LOCACAO, PERFIL_SEM_IBSCBS],
        "perfil_padrao_id": "residencial",
        "tomadores": [TOMADOR_IMOVEL],
    }

    def test_preparar_previa_aplica_classificacao_e_imovel_do_tomador_casado(self):
        l = Lancamento(tomador_nome="outro nome", tomador_documento="12345678900", valor=1500.0, competencia="2026-12")
        item = previa.preparar_previa(self.EMPRESA, [l])[0]
        self.assertTrue(item.lancamento.incluir_ibscbs)
        self.assertEqual(item.lancamento.ibscbs_cclasstrib, "200027")
        self.assertEqual(item.lancamento.ibscbs_imovel_cmun, "4106902")
        self.assertEqual(item.lancamento.ibscbs_unidades_imobiliarias[0]["inscimobfisc"], "12345")

    def test_preparar_previa_sem_perfil_casado_nao_aplica_nada(self):
        l = Lancamento(tomador_nome="Desconhecido", tomador_documento="22222222222", valor=900.0, competencia="2026-12")
        item = previa.preparar_previa(self.EMPRESA, [l])[0]
        self.assertFalse(item.lancamento.incluir_ibscbs)

    def test_aplicar_perfil_na_tela_tambem_aplica_ibscbs_e_imovel(self):
        l = Lancamento(tomador_nome="Novo", tomador_documento="44444444444", valor=1500.0, competencia="2026-12")
        item = previa.preparar_previa(self.EMPRESA, [l])[0]
        item.tomador = TOMADOR_IMOVEL
        previa.aplicar_perfil(item, "residencial", self.EMPRESA, salvar_regra=False)
        self.assertTrue(item.lancamento.incluir_ibscbs)
        self.assertEqual(item.lancamento.ibscbs_cclasstrib, "200027")
        self.assertEqual(item.lancamento.ibscbs_imovel_cmun, "4106902")


if __name__ == "__main__":
    unittest.main()
