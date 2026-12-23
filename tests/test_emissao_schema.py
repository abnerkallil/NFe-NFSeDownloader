import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf.emissao import config_schema as es


class ConfiguracaoPadrao(unittest.TestCase):
    def test_tem_um_perfil_padrao_valido(self):
        cfg = es.configuracao_padrao()
        self.assertEqual(len(cfg["perfis"]), 1)
        self.assertEqual(cfg["perfil_padrao_id"], cfg["perfis"][0]["id"])
        self.assertEqual(cfg["versao"], es.VERSAO_ATUAL)

    def test_nao_esta_completa_sem_dados(self):
        self.assertFalse(es.configuracao_completa(es.configuracao_padrao()))

    def test_completa_com_regime_im_municipio_endereco_e_perfil(self):
        cfg = es.configuracao_padrao()
        cfg["regime"], cfg["inscricao_municipal"], cfg["municipio"] = "simples", "12345", "Londrina"
        cfg["endereco"]["logradouro"] = "Rua Teste"
        cfg["perfis"][0].update({"ctn": "0107", "nbs": "110021000"})
        self.assertTrue(es.configuracao_completa(cfg))

    def test_completa_sem_im_pois_e_opcional(self):
        cfg = es.configuracao_padrao()
        cfg["regime"], cfg["municipio"] = "simples", "Londrina"
        cfg["endereco"]["logradouro"] = "Rua Teste"
        cfg["perfis"][0].update({"ctn": "0107", "nbs": "110021000"})
        self.assertTrue(es.configuracao_completa(cfg))

    def test_sem_endereco_do_prestador_nao_esta_completa(self):
        cfg = es.configuracao_padrao()
        cfg["regime"], cfg["inscricao_municipal"], cfg["municipio"] = "simples", "12345", "Londrina"
        cfg["perfis"][0].update({"ctn": "0107", "nbs": "110021000"})
        self.assertFalse(es.configuracao_completa(cfg))

    def test_perfil_inativo_nao_conta(self):
        cfg = es.configuracao_padrao()
        cfg["regime"], cfg["inscricao_municipal"], cfg["municipio"] = "simples", "12345", "Londrina"
        cfg["endereco"]["logradouro"] = "Rua Teste"
        cfg["perfis"][0].update({"ctn": "0107", "nbs": "110021000", "ativo": False})
        self.assertFalse(es.configuracao_completa(cfg))


class PisCofinsRegra(unittest.TestCase):
    def test_mei_proibido(self):
        self.assertEqual(es.pis_cofins_regra("mei"), "proibido")

    def test_simples_opcional(self):
        self.assertEqual(es.pis_cofins_regra("simples"), "opcional")

    def test_presumido_e_real_obrigatorio(self):
        self.assertEqual(es.pis_cofins_regra("presumido"), "obrigatorio")
        self.assertEqual(es.pis_cofins_regra("real"), "obrigatorio")


class IssqnRegra(unittest.TestCase):
    def test_mei_nao_aplica(self):
        self.assertEqual(es.issqn_regra("mei"), "nao_aplica")

    def test_demais_regimes_aplicam(self):
        for regime in ("simples", "presumido", "real"):
            self.assertEqual(es.issqn_regra(regime), "aplica")


class EnumsOficiais(unittest.TestCase):
    def test_perfil_padrao_usa_tributavel_e_nao_retido(self):
        p = es.perfil_padrao()
        self.assertEqual(p["issqn"], {"trib_issqn": 1, "tp_ret_issqn": 1})
        self.assertEqual(es.TRIB_ISSQN[1], "Operação tributável")
        self.assertEqual(es.TP_RET_ISSQN[1], "Não retido")

    def test_ferreira_maria_e_nao_incidencia(self):
        p = es.perfil_padrao("Locação residencial")
        p["ctn"], p["nbs"] = "99.01.01", "110021000"
        p["issqn"]["trib_issqn"] = 4
        self.assertEqual(es.TRIB_ISSQN[p["issqn"]["trib_issqn"]], "Não incidência")

    def test_pis_cofins_padrao_nao_retido(self):
        self.assertEqual(es.pis_cofins_padrao()["tp_ret_pis_cofins"], 0)
        self.assertEqual(es.TP_RET_PISCOFINS[0], "PIS/COFINS/CSLL não retidos")

    def test_tp_ret_pis_cofins_tem_as_10_opcoes_confirmadas_no_xsd(self):
        self.assertEqual(set(es.TP_RET_PISCOFINS.keys()), set(range(10)))

    def test_cst_piscofins_validos_nao_e_faixa_continua(self):
        self.assertIn("09", es.CST_PISCOFINS_VALIDOS)
        self.assertNotIn("10", es.CST_PISCOFINS_VALIDOS)
        self.assertIn("99", es.CST_PISCOFINS_VALIDOS)
        self.assertEqual(len(es.CST_PISCOFINS_VALIDOS), 34)

    def test_perfil_padrao_sem_campo_ibscbs_proprio(self):
        """IBS/CBS agora mora no `Lancamento` (por nota), não no perfil — ver `lancamento.py`."""
        self.assertNotIn("ibscbs_futuro", es.perfil_padrao())


class Migracao(unittest.TestCase):
    def test_dict_vazio_vira_configuracao_padrao_valida(self):
        cfg = es.migrar({})
        self.assertEqual(cfg["versao"], es.VERSAO_ATUAL)
        self.assertEqual(len(cfg["perfis"]), 1)

    def test_none_tambem_funciona(self):
        cfg = es.migrar(None)
        self.assertEqual(len(cfg["perfis"]), 1)

    def test_preenche_subchaves_que_faltam_num_perfil_salvo_antigo(self):
        bruto = {"versao": 1, "regime": "presumido", "perfis": [{"id": "perfil_x", "nome": "Serviço", "ctn": "0107"}]}
        cfg = es.migrar(bruto)
        p = cfg["perfis"][0]
        self.assertEqual(p["id"], "perfil_x")
        self.assertEqual(p["ctn"], "0107")
        self.assertIn("pis_cofins", p)
        self.assertEqual(p["pis_cofins"]["incluir"], False)
        self.assertEqual(p["issqn"], es.issqn_padrao())

    def test_perfil_padrao_id_orfao_e_corrigido(self):
        bruto = {"perfis": [{"id": "perfil_x"}], "perfil_padrao_id": "nao_existe"}
        cfg = es.migrar(bruto)
        self.assertEqual(cfg["perfil_padrao_id"], "perfil_x")

    def test_tomador_com_perfil_id_orfao_fica_sem_perfil(self):
        bruto = {"perfis": [{"id": "perfil_x"}], "tomadores": [{"id": "t1", "perfil_id": "sumiu"}]}
        cfg = es.migrar(bruto)
        self.assertIsNone(cfg["tomadores"][0]["perfil_id"])

    def test_nao_perde_chave_desconhecida_de_versao_futura(self):
        cfg = es.migrar({"algo_novo_do_futuro": 42})
        self.assertEqual(cfg["algo_novo_do_futuro"], 42)

    def test_preenche_endereco_do_prestador_que_falta(self):
        cfg = es.migrar({"endereco": {"logradouro": "Rua X"}})
        self.assertEqual(cfg["endereco"]["logradouro"], "Rua X")
        self.assertEqual(cfg["endereco"]["cep"], "")

    def test_endereco_do_tomador_ganha_codigo_municipio_ibge_que_faltava(self):
        cfg = es.migrar({"tomadores": [{"id": "t1", "endereco": {"logradouro": "Rua X"}}]})
        self.assertEqual(cfg["tomadores"][0]["endereco"]["codigo_municipio_ibge"], "")

    def test_config_antiga_sem_versao_leiaute_vira_101(self):
        """v1 -> v2 (Etapa 1.1): config salva antes do campo existir não muda de leiaute sozinha."""
        bruto = {"versao": 1, "regime": "presumido"}
        cfg = es.migrar(bruto)
        self.assertEqual(cfg["versao_leiaute"], "1.01")
        self.assertEqual(cfg["versao"], es.VERSAO_ATUAL)

    def test_versao_leiaute_invalida_cai_para_101(self):
        cfg = es.migrar({"versao_leiaute": "9.99"})
        self.assertEqual(cfg["versao_leiaute"], "1.01")

    def test_versao_leiaute_102_e_preservada(self):
        cfg = es.migrar({"versao_leiaute": "1.02"})
        self.assertEqual(cfg["versao_leiaute"], "1.02")

    def test_config_antiga_sem_ambiente_vira_1(self):
        """v2 -> v3 (Etapa 5.2): config salva antes do campo existir não muda de ambiente sozinha."""
        bruto = {"versao": 2, "versao_leiaute": "1.01"}
        cfg = es.migrar(bruto)
        self.assertEqual(cfg["ambiente"], "1")
        self.assertEqual(cfg["versao"], es.VERSAO_ATUAL)

    def test_ambiente_invalido_cai_para_1(self):
        cfg = es.migrar({"ambiente": "9"})
        self.assertEqual(cfg["ambiente"], "1")

    def test_ambiente_2_e_preservado(self):
        """Migração nunca força "2" sozinha, mas também não desfaz a escolha manual de uma
        empresa já configurada (ex.: piloto Empresa Exemplo)."""
        cfg = es.migrar({"ambiente": "2", "versao_leiaute": "1.02"})
        self.assertEqual(cfg["ambiente"], "2")
        self.assertEqual(cfg["versao_leiaute"], "1.02")


class AmbienteELeiaute(unittest.TestCase):
    """Etapa 5.2: `ambiente` e `versao_leiaute` são escolhidos juntos pela tela de configuração."""

    def test_ambiente_1_mapeia_leiaute_101(self):
        self.assertEqual(es.versao_leiaute_por_ambiente("1"), "1.01")

    def test_ambiente_2_mapeia_leiaute_102(self):
        self.assertEqual(es.versao_leiaute_por_ambiente("2"), "1.02")

    def test_ambiente_desconhecido_cai_para_101(self):
        self.assertEqual(es.versao_leiaute_por_ambiente("9"), "1.01")

    def test_configuracao_padrao_comeca_no_ambiente_1(self):
        cfg = es.configuracao_padrao()
        self.assertEqual(cfg["ambiente"], "1")


class Marcadores(unittest.TestCase):
    def test_troca_mes_e_ano(self):
        self.assertEqual(es.aplicar_marcadores("Serviços de {MES}/{ANO}", 10, 2026), "Serviços de Outubro/2026")

    def test_texto_sem_marcador_fica_igual(self):
        self.assertEqual(es.aplicar_marcadores("Serviços de consultoria", 10, 2026), "Serviços de consultoria")

    def test_texto_vazio(self):
        self.assertEqual(es.aplicar_marcadores("", 1, 2026), "")


class DescricaoEInfoEfetivas(unittest.TestCase):
    def setUp(self):
        self.perfil = es.perfil_padrao("Locação residencial")
        self.perfil["descricao"] = {"modo": "mes_ano", "texto": "Aluguel de {MES}/{ANO}"}
        self.perfil["informacoes_complementares"] = "Sem incidência de ISS (imóvel residencial)."

    def test_sem_tomador_usa_o_perfil(self):
        self.assertEqual(es.descricao_efetiva(self.perfil, None, 11, 2026), "Aluguel de Novembro/2026")
        self.assertEqual(es.informacoes_complementares_efetivas(self.perfil, None), "Sem incidência de ISS (imóvel residencial).")

    def test_tomador_herdando_usa_o_perfil(self):
        t = es.tomador_padrao("Fulano")
        self.assertEqual(es.descricao_efetiva(self.perfil, t, 11, 2026), "Aluguel de Novembro/2026")

    def test_tomador_com_descricao_fixa_propria_sobrepoe(self):
        t = es.tomador_padrao("Fulano")
        t["descricao"] = {"modo": "fixo", "texto": "Texto exclusivo deste tomador"}
        self.assertEqual(es.descricao_efetiva(self.perfil, t, 11, 2026), "Texto exclusivo deste tomador")

    def test_tomador_com_info_fixa_propria_sobrepoe(self):
        t = es.tomador_padrao("Fulano")
        t["informacoes_complementares"] = {"modo": "fixo", "texto": "Nota específica"}
        self.assertEqual(es.informacoes_complementares_efetivas(self.perfil, t), "Nota específica")


class EncontrarTomador(unittest.TestCase):
    def setUp(self):
        self.cfg = es.configuracao_padrao()
        t1 = es.tomador_padrao("Joana Exemplo da Silva")
        t1.update({"documento": "123.456.789-00", "modo_identificacao": "documento",
                   "endereco_livre": "Rua Exemplo, nº 100 - Frente"})
        t2 = es.tomador_padrao("Sem documento")
        t2.update({"documento": "", "modo_identificacao": "endereco", "endereco_livre": "Rua Teste, 10"})
        self.cfg["tomadores"] = [t1, t2]

    def test_casa_por_documento_mesmo_com_formatacao_diferente(self):
        achado = es.encontrar_tomador(self.cfg, documento="12345678900")
        self.assertEqual(achado["nome"], "Joana Exemplo da Silva")

    def test_casa_por_nome_quando_documento_nao_bate(self):
        achado = es.encontrar_tomador(self.cfg, documento="00000000000", nome="joana exemplo da silva")
        self.assertEqual(achado["nome"], "Joana Exemplo da Silva")

    def test_casa_por_endereco_quando_nao_ha_documento_cadastrado(self):
        achado = es.encontrar_tomador(self.cfg, documento="", nome="Outra Pessoa", endereco="rua teste, 10")
        self.assertEqual(achado["nome"], "Sem documento")

    def test_sem_casamento_devolve_none(self):
        self.assertIsNone(es.encontrar_tomador(self.cfg, documento="12312312312", nome="Ninguém", endereco="Nenhum lugar"))

    def test_tomador_inativo_nao_casa(self):
        self.cfg["tomadores"][0]["ativo"] = False
        self.assertIsNone(es.encontrar_tomador(self.cfg, documento="12345678900"))


class EncontrarTomadorDocumentoDuplicado(unittest.TestCase):
    """Caso real: duas casas (perfis) diferentes pra mesma pessoa, mesmo CPF."""

    def setUp(self):
        self.cfg = es.configuracao_padrao()
        self.perfil_casa = es.perfil_padrao("Locação residencial")
        self.perfil_salao = es.perfil_padrao("Locação não residencial")
        self.cfg["perfis"] = [self.perfil_casa, self.perfil_salao]
        t_casa = es.tomador_padrao("Maria - Casa")
        t_casa.update({"documento": "44444444444", "perfil_id": self.perfil_casa["id"]})
        t_salao = es.tomador_padrao("Maria - Salão")
        t_salao.update({"documento": "44444444444", "perfil_id": self.perfil_salao["id"]})
        self.cfg["tomadores"] = [t_casa, t_salao]

    def test_documento_igual_sozinho_e_ambiguo_devolve_none(self):
        self.assertIsNone(es.encontrar_tomador(self.cfg, documento="44444444444"))

    def test_desempata_pelo_nome_exato_do_lancamento(self):
        achado = es.encontrar_tomador(self.cfg, documento="44444444444", nome="Maria - Salão")
        self.assertEqual(achado["nome"], "Maria - Salão")

    def test_desempata_pelo_perfil_quando_o_lancamento_tem_override(self):
        achado = es.encontrar_tomador(self.cfg, documento="44444444444", perfil_nome="Locação residencial")
        self.assertEqual(achado["nome"], "Maria - Casa")

    def test_nome_que_nao_bate_com_nenhum_cai_pro_perfil(self):
        achado = es.encontrar_tomador(self.cfg, documento="44444444444", nome="Maria",
                                       perfil_nome="Locação não residencial")
        self.assertEqual(achado["nome"], "Maria - Salão")

    def test_sem_como_desempatar_continua_none(self):
        achado = es.encontrar_tomador(self.cfg, documento="44444444444", nome="Maria")
        self.assertIsNone(achado)

    def test_desempata_pelo_endereco_quando_o_nome_bruto_e_igual(self):
        """Caso real: as duas linhas de "Maria da Silva Exemplo" têm
        o MESMO nome bruto (o documento do cliente não dá nome diferente por imóvel) — só o
        endereço separa. Nome do cadastro continua podendo ser igual ao nome bruto do documento."""
        self.cfg["tomadores"][0]["nome"] = "Maria da Silva Exemplo"
        self.cfg["tomadores"][0]["endereco_livre"] = "Rua das Flores, nº 44, A - Frente - Bairro Exemplo Cidade Exemplo - PR"
        self.cfg["tomadores"][1]["nome"] = "Maria da Silva Exemplo"
        self.cfg["tomadores"][1]["endereco_livre"] = "Rua dos Ipês, nº 114 - 1 Salão - Bairro Exemplo Cidade Exemplo - PR"
        achado = es.encontrar_tomador(self.cfg, documento="44444444444", nome="Maria da Silva Exemplo",
                                       endereco="Rua dos Ipês, nº 114 - 1 Salão - Bairro Exemplo Cidade Exemplo - PR")
        self.assertEqual(achado["nome"], "Maria da Silva Exemplo")
        self.assertIs(achado, self.cfg["tomadores"][1])


class CasamentoPorEnderecoNormalizacaoForte(unittest.TestCase):
    """Caso real: vários imóveis na mesma rua/número, diferindo só no
    complemento, e a pontuação do documento varia de mês a mês sem mudar de imóvel."""

    def setUp(self):
        self.cfg = es.configuracao_padrao()
        t_a = es.tomador_padrao("Cliente1 - Casa A")
        t_a.update({"documento": "11111111111", "modo_identificacao": "endereco",
                    "endereco_livre": "Rua das Acácias, nº 85, A - Frente - Bairro Exemplo Cidade Exemplo - PR"})
        t_b = es.tomador_padrao("Cliente2 - Casa B")
        t_b.update({"documento": "22222222222", "modo_identificacao": "endereco",
                    "endereco_livre": "Rua das Acácias, nº 85, B - Frente - Bairro Exemplo Cidade Exemplo - PR"})
        t_fundo = es.tomador_padrao("Cliente3 - Fundo")
        t_fundo.update({"documento": "33333333333", "modo_identificacao": "endereco",
                        "endereco_livre": "Rua das Acácias, nº 85 - Fundo - Bairro Exemplo Cidade Exemplo - PR"})
        self.cfg["tomadores"] = [t_a, t_b, t_fundo]

    def test_casa_a_unidade_certa_mesmo_sem_documento(self):
        achado = es.encontrar_tomador(
            self.cfg, documento="", nome="",
            endereco="Rua das Acácias, nº 85, B - Frente - Bairro Exemplo Cidade Exemplo - PR")
        self.assertEqual(achado["nome"], "Cliente2 - Casa B")

    def test_pontuacao_diferente_no_mes_seguinte_ainda_casa(self):
        """Mesmo imóvel, mês seguinte: hífen a mais, vírgula a menos — tem que casar igual."""
        achado = es.encontrar_tomador(
            self.cfg, documento="", nome="",
            endereco="Rua das Acácias nº 85 - A - Frente - Bairro Exemplo Cidade Exemplo - PR")
        self.assertEqual(achado["nome"], "Cliente1 - Casa A")

    def test_endereco_sem_complemento_fica_ambiguo_entre_as_tres_unidades(self):
        """Sem o complemento ("A"/"B"/"Fundo"), não dá pra saber qual das três — fica ambíguo de
        propósito, não escolhe a primeira à toa."""
        achado = es.encontrar_tomador(
            self.cfg, documento="", nome="",
            endereco="Rua das Acácias, nº 85 - Bairro Exemplo Cidade Exemplo - PR")
        self.assertIsNone(achado)

    def test_endereco_duplicado_fica_marcado(self):
        self.cfg["tomadores"].append(dict(self.cfg["tomadores"][0], id="t_dup", nome="Cadastro repetido"))
        duplicados = es.tomadores_com_endereco_duplicado(self.cfg)
        self.assertIn(self.cfg["tomadores"][0]["id"], duplicados)
        self.assertIn("t_dup", duplicados)
        self.assertNotIn(self.cfg["tomadores"][1]["id"], duplicados)


class IdentificacaoTomador(unittest.TestCase):
    def test_herda_o_padrao_da_empresa_por_padrao(self):
        cfg = es.configuracao_padrao()
        t = es.tomador_padrao("Qualquer um")
        self.assertEqual(es.modo_identificacao_efetivo(cfg, t), "documento")

    def test_tomador_pode_sobrepor_para_endereco(self):
        cfg = es.configuracao_padrao()
        t = es.tomador_padrao("Tomador Exemplo - inquilino")
        t["modo_identificacao"] = "endereco"
        self.assertEqual(es.modo_identificacao_efetivo(cfg, t), "endereco")

    def test_endereco_completo_junta_as_partes_preenchidas(self):
        t = es.tomador_padrao("Inquilino")
        t["endereco"].update({"logradouro": "Rua Exemplo", "numero": "100", "bairro": "Bairro Exemplo",
                              "municipio": "Cidade Exemplo", "uf": "PR"})
        self.assertEqual(es.endereco_completo(t), "Rua Exemplo, 100, Bairro Exemplo, Cidade Exemplo, PR")

    def test_endereco_completo_cai_no_texto_livre_sem_campos_estruturados(self):
        t = es.tomador_padrao("Inquilino")
        t["endereco_livre"] = "Rua Teste, 10"
        self.assertEqual(es.endereco_completo(t), "Rua Teste, 10")

    def test_migracao_preenche_endereco_estruturado_que_falta(self):
        cfg = es.migrar({"tomadores": [{"id": "t1", "endereco": {"logradouro": "Rua X"}}]})
        self.assertEqual(cfg["tomadores"][0]["endereco"]["uf"], "")
        self.assertEqual(cfg["tomadores"][0]["endereco"]["logradouro"], "Rua X")

    def test_modo_identificacao_invalido_vira_herdar(self):
        cfg = es.migrar({"tomadores": [{"id": "t1", "modo_identificacao": "lixo"}]})
        self.assertEqual(cfg["tomadores"][0]["modo_identificacao"], "herdar")


if __name__ == "__main__":
    unittest.main()
