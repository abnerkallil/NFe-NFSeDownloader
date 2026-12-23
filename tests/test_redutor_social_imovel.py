"""Redutor social por imóvel/mês (art. 260, LC 214/2025, red. LC 227/2026 — ver
`.notes/redutor-social-locacao-22-12-2026.md`, lida por inteiro pela
consultoria em 22/12/2026). Cobre o pedido do Abner de 22/12/2026: uso geral, não só os casos dele
— o código anterior dava o redutor cheio a cada nota/unidade de forma independente, dobrando o
abatimento quando o mesmo imóvel tinha 2+ notas no mesmo mês ou 2+ unidades no mesmo lançamento.

O que a Sefin Nacional de fato valida ao receber esse rateio por imóvel/mês (em vez do valor cheio
por nota) NÃO ESTÁ CONFIRMADO em fonte oficial nesta sessão — ver aviso em
`dps._aplicar_redutor_social`. Estes testes cobrem a lógica do app, não uma confirmação oficial."""
import pathlib
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from adge_nf import emissao_ui
from adge_nf.emissao import config_schema as es
from adge_nf.emissao import dps
from adge_nf.emissao import historico
from adge_nf.emissao import previa, transmissao
from adge_nf.emissao.lancamento import Lancamento

EMPRESA = {"nome": "ADGE SERVIÇOS LTDA", "cnpj": "11.222.333/0001-81"}
REDUTOR_VIGENTE = 600.0


def empresa_emissao(**over):
    base = es.migrar({"regime": "simples", "inscricao_municipal": "123", "municipio": "Londrina",
                       "uf": "PR", "codigo_municipio_ibge": "4113700",
                       "redutor_social_locacao_valor": REDUTOR_VIGENTE,
                       # só usado por montar_xml (obrigatório pro regime simples, E0710/E0712/
                       # E0713) - os testes de montar_campos puro nem chegam a ler isto, mas os de
                       # DialogoEmissao._transmitir_um (classe RedutorNoLoteDeTransmissao) chamam
                       # montar_xml de verdade e precisam dele preenchido.
                       "simples": {"aliquota_mes": 0.06}})
    base.update(over)
    return base


EMPRESA_EMISSAO = empresa_emissao()


def perfil_imovel(**over):
    p = es.perfil_padrao("Locação de imóvel residencial")
    p.update({
        "ctn": "99.03.01 - Locação de imóvel", "nbs": "1.1002.10.00 - Locação residencial",
        "issqn": {"trib_issqn": 4, "tp_ret_issqn": 1},
        "pis_cofins": {"incluir": False},  # regime simples: opcional, fica fora sem erro
    })
    p.update(over)
    return p


PERFIL_IMOVEL = perfil_imovel()


def unidade(endereco_num="100", cib="", bairro="Centro", logradouro="Rua A", complemento=""):
    return {
        "inscimobfisc": "", "cib": cib,
        "endereco": {"cep": "86000000", "logradouro": logradouro, "numero": endereco_num,
                     "complemento": complemento, "bairro": bairro},
        "ajustes": [],
    }


def copia_unidade(u: dict) -> dict:
    """`_ibscbs()` (dps.py) faz só uma cópia rasa de cada unidade e MUTA a lista `ajustes` dela
    (`setdefault("ajustes", []).append(...)`) — por isso os testes nunca devem passar o mesmo
    objeto `unidade()` (nem um `dict(u)` raso, que ainda compartilha a lista/sub-dicts) para
    lançamentos diferentes, senão o ajuste de UM lançamento vaza para o outro só porque a lista é
    o mesmo objeto em memória. Esta função garante uma cópia de verdade (endereço e ajustes
    próprios) para cada lançamento de teste."""
    return {**u, "endereco": dict(u.get("endereco") or {}), "ajustes": list(u.get("ajustes") or [])}


def lancamento_imovel(valor: float, competencia: str, unidades: list, **over) -> Lancamento:
    kwargs = dict(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=valor,
                  competencia=competencia, data_prestacao=f"{competencia}-05",
                  incluir_ibscbs=True, ibscbs_imovel_cmun="4113700", ibscbs_c_ind_op="020101",
                  ibscbs_unidades_imobiliarias=unidades,
                  # só exigidos por `montar_xml`/`Lancamento.validar` (IBS/CBS: falta o CST ou o
                  # cClassTrib) - os testes de `dps.montar_campos` puro não chegam a validar isso,
                  # mas os de `DialogoEmissao._transmitir_um` (RedutorNoLoteDeTransmissao) chamam
                  # montar_xml de verdade.
                  ibscbs_cst="000", ibscbs_cclasstrib="000001")
    kwargs.update(over)
    return Lancamento(**kwargs)


def ajuste_04(campos: dict, indice_unidade: int = 0) -> dict | None:
    unidades = campos["ibscbs"]["imovel"]["unidades"]
    for aj in unidades[indice_unidade].get("ajustes") or []:
        if aj.get("tipo") == "04":
            return aj
    return None


class UmaNota(unittest.TestCase):
    def test_uma_nota_recebe_o_valor_cheio(self):
        lanc = lancamento_imovel(1000.0, "2026-11", [unidade()])
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        aj = ajuste_04(campos)
        self.assertIsNotNone(aj)
        self.assertEqual(aj["valor"], REDUTOR_VIGENTE)
        # sem motivo: valor cheio, nada a explicar na prévia
        self.assertNotIn("_redutor_social_motivo", campos["ibscbs"]["imovel"]["unidades"][0])

    def test_sem_elegibilidade_ctn_nbs_nao_aplica(self):
        perfil = perfil_imovel(ctn="17.09.01 - Locação de bens móveis")
        lanc = lancamento_imovel(1000.0, "2026-11", [unidade()])
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, perfil, None, lanc)
        self.assertIsNone(ajuste_04(campos))


class DuasNotasMesmoImovelMesmoMes(unittest.TestCase):
    """A 2ª nota do mesmo imóvel no mesmo mês recebe só o que sobrou do redutor."""

    def test_segunda_nota_recebe_o_restante(self):
        abatido = {}
        u = unidade()
        lanc1 = lancamento_imovel(1000.0, "2026-11", [copia_unidade(u)])
        campos1 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc1,
                                     redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos1)["valor"], REDUTOR_VIGENTE)

        lanc2 = lancamento_imovel(1000.0, "2026-11", [copia_unidade(u)])
        campos2 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc2,
                                     redutor_ja_abatido=abatido)
        # já esgotado: valor cheio já foi todo pra primeira nota
        self.assertIsNone(ajuste_04(campos2))
        motivo = campos2["ibscbs"]["imovel"]["unidades"][0].get("_redutor_social_motivo", "")
        self.assertIn("esgotado", motivo)

    def test_terceira_nota_parcial_quando_sobra_pouco(self):
        abatido = {}
        u = unidade()
        # duas notas de R$ 450 cada: a 1ª consome 450 do redutor de 600 (limitada pela base dela,
        # não pelo que falta no imóvel); a 2ª só tem 150 de sobra no imóvel.
        lanc1 = lancamento_imovel(450.0, "2026-11", [copia_unidade(u)])
        campos1 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc1,
                                     redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos1)["valor"], 450.0)

        lanc2 = lancamento_imovel(450.0, "2026-11", [copia_unidade(u)])
        campos2 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc2,
                                     redutor_ja_abatido=abatido)
        aj2 = ajuste_04(campos2)
        self.assertIsNotNone(aj2)
        self.assertEqual(aj2["valor"], 150.0)
        motivo = campos2["ibscbs"]["imovel"]["unidades"][0].get("_redutor_social_motivo", "")
        self.assertIn("450.00", motivo)


class ImoveisDistintos(unittest.TestCase):
    def test_imoveis_diferentes_cada_um_recebe_o_valor_cheio(self):
        abatido = {}
        lanc1 = lancamento_imovel(1000.0, "2026-11", [unidade(logradouro="Rua A", endereco_num="100")])
        campos1 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc1,
                                     redutor_ja_abatido=abatido)
        lanc2 = lancamento_imovel(1000.0, "2026-11", [unidade(logradouro="Rua B", endereco_num="200")])
        campos2 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc2,
                                     redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos1)["valor"], REDUTOR_VIGENTE)
        self.assertEqual(ajuste_04(campos2)["valor"], REDUTOR_VIGENTE)


class MesDiferente(unittest.TestCase):
    def test_mesmo_imovel_mes_seguinte_recebe_o_valor_cheio_de_novo(self):
        abatido = {}
        u = unidade()
        lanc_nov = lancamento_imovel(1000.0, "2026-11", [copia_unidade(u)])
        campos_nov = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc_nov,
                                        redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos_nov)["valor"], REDUTOR_VIGENTE)

        lanc_dez = lancamento_imovel(1000.0, "2026-12", [copia_unidade(u)])
        campos_dez = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc_dez,
                                        redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos_dez)["valor"], REDUTOR_VIGENTE)


class AluguelMenorQueORedutor(unittest.TestCase):
    def test_limitado_a_base_de_calculo_liquida(self):
        lanc = lancamento_imovel(400.0, "2026-11", [unidade()])
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        aj = ajuste_04(campos)
        self.assertEqual(aj["valor"], 400.0)
        motivo = campos["ibscbs"]["imovel"]["unidades"][0].get("_redutor_social_motivo", "")
        self.assertIn("base de cálculo líquida", motivo)

    def test_nunca_fica_negativo(self):
        lanc = lancamento_imovel(0.0, "2026-11", [unidade()])
        lanc.excluir = False  # valor 0 marcaria excluir no __post_init__; só pra isolar este teste
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        self.assertIsNone(ajuste_04(campos))


class DuasUnidadesNoMesmoLancamento(unittest.TestCase):
    """Cada unidade (imóvel) do mesmo lançamento recebe o SEU PRÓPRIO redutor — correção do bug
    anterior, que replicava o mesmo valor calculado pra todas as unidades."""

    def test_cada_unidade_recebe_seu_proprio_valor(self):
        abatido = {}
        # a 1ª unidade já teve o redutor cheio consumido antes (outra nota do mesmo imóvel); a 2ª é
        # de um imóvel novo, ainda com o valor cheio disponível.
        u1 = unidade(logradouro="Rua A", endereco_num="100")
        chave1 = es.chave_imovel_unidade(u1)
        abatido[(chave1, "2026-11")] = REDUTOR_VIGENTE
        u2 = unidade(logradouro="Rua B", endereco_num="200")
        lanc = lancamento_imovel(1000.0, "2026-11", [copia_unidade(u1), copia_unidade(u2)])
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc,
                                    redutor_ja_abatido=abatido)
        self.assertIsNone(ajuste_04(campos, 0))   # imóvel 1: já esgotado
        self.assertEqual(ajuste_04(campos, 1)["valor"], REDUTOR_VIGENTE)  # imóvel 2: valor cheio

    def test_mesmo_imovel_duas_vezes_no_mesmo_lancamento_nao_dobra(self):
        abatido = {}
        u = unidade()
        lanc = lancamento_imovel(1000.0, "2026-11", [copia_unidade(u), copia_unidade(u)])
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc,
                                    redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos, 0)["valor"], REDUTOR_VIGENTE)
        self.assertIsNone(ajuste_04(campos, 1))  # mesmo imóvel, mesmo lançamento: não dobra


class CopropriedadeMenorQue100PorCento(unittest.TestCase):
    """Decisão do Abner em 22/12/2026: o valor digitado (manual ou vindo do cadastro do tomador,
    caminho usado também pela importação de planilha) é o TOTAL do aluguel do imóvel (`vTotOper`) —
    o app calcula a COTA do co-proprietário: `vServ = pCopropriedade × vTotOper`, e o mesmo rateio
    vale para os descontos incondicionado/condicionado e para a base do redutor social (nenhuma
    confirmação oficial de que o redutor deva ser rateado — ver `dps._aplicar_redutor_social` — mas
    é coerente com a base que esta nota, desta cota, efetivamente declara). Com 100% (ou sem
    informar, padrão do `Lancamento`) nada muda."""

    def test_100_por_cento_nao_muda_nada(self):
        lanc = lancamento_imovel(1000.0, "2026-11", [unidade()], ibscbs_imovel_pcopropriedade=100.0,
                                  desconto_incondicionado=100.0, desconto_condicionado=50.0)
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        v = campos["valores"]
        self.assertEqual(v["valor_servico"], 1000.0)
        self.assertEqual(v["desconto_incondicionado"], 100.0)
        self.assertEqual(v["desconto_condicionado"], 50.0)

    def test_50_por_cento_calcula_a_cota_manual(self):
        lanc = lancamento_imovel(1000.0, "2026-11", [unidade()], ibscbs_imovel_pcopropriedade=50.0,
                                  desconto_incondicionado=100.0, desconto_condicionado=50.0)
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        v = campos["valores"]
        self.assertEqual(v["valor_servico"], 500.0)
        self.assertEqual(v["desconto_incondicionado"], 50.0)
        self.assertEqual(v["desconto_condicionado"], 25.0)

    def test_33_33_por_cento_com_desconto_arredonda_em_centavos(self):
        lanc = lancamento_imovel(1000.0, "2026-11", [unidade()],
                                  ibscbs_imovel_pcopropriedade=100 / 3,
                                  desconto_incondicionado=100.0, desconto_condicionado=50.0)
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        v = campos["valores"]
        self.assertEqual(v["valor_servico"], 333.33)
        self.assertEqual(v["desconto_incondicionado"], 33.33)
        self.assertEqual(v["desconto_condicionado"], 16.67)

    def test_via_cadastro_do_tomador_mesmo_caminho_da_planilha(self):
        """A importação de planilha casa o lançamento com um tomador cadastrado e usa
        `es.aplicar_imovel_do_tomador` pra trazer a copropriedade do cadastro do imóvel — o mesmo
        caminho usado pelo lançamento manual quando o tomador já está casado. Aqui simulamos esse
        casamento direto, sem depender da leitura do arquivo .xlsx."""
        tomador = {
            "endereco": {"codigo_municipio_ibge": "4113700"},
            "imovel": {"inscricao_imobiliaria": "", "cib": "", "copropriedade": 50.0},
        }
        lanc = Lancamento(tomador_nome="Fulano de Tal", tomador_documento="12345678901", valor=1000.0,
                           competencia="2026-11", data_prestacao="2026-11-05",
                           incluir_ibscbs=True, ibscbs_c_ind_op="020101",
                           ibscbs_cst="000", ibscbs_cclasstrib="000001")
        es.aplicar_imovel_do_tomador(lanc, tomador)
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        self.assertEqual(campos["valores"]["valor_servico"], 500.0)

    def test_redutor_social_usa_a_base_da_cota_nao_do_total(self):
        """O redutor nunca pode abater mais do que a base líquida que ESTA nota, desta cota,
        declara — se usasse o total (1000) em vez da cota (500), o redutor sairia maior do que a
        própria base de cálculo da nota, o que não faz sentido."""
        lanc = lancamento_imovel(500.0, "2026-11", [unidade()], ibscbs_imovel_pcopropriedade=50.0)
        campos = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc)
        self.assertEqual(campos["valores"]["valor_servico"], 250.0)
        aj = ajuste_04(campos)
        self.assertIsNotNone(aj)
        self.assertEqual(aj["valor"], 250.0)  # limitado pela base líquida da COTA (250), não do total (500)
        motivo = campos["ibscbs"]["imovel"]["unidades"][0].get("_redutor_social_motivo", "")
        self.assertIn("base de cálculo líquida", motivo)


class AjusteManualPrevalece(unittest.TestCase):
    def test_ajuste_manual_nao_e_sobrescrito_mas_consome_a_cota(self):
        abatido = {}
        u_manual = unidade()
        u_manual["ajustes"] = [{"tipo": "04", "descricao": "manual", "valor": 500.0}]
        lanc1 = lancamento_imovel(1000.0, "2026-11", [u_manual])
        campos1 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc1,
                                     redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos1)["valor"], 500.0)  # não mexeu no manual

        lanc2 = lancamento_imovel(1000.0, "2026-11", [unidade()])  # mesmo imóvel, nota seguinte
        campos2 = dps.montar_campos(EMPRESA, EMPRESA_EMISSAO, PERFIL_IMOVEL, None, lanc2,
                                     redutor_ja_abatido=abatido)
        self.assertEqual(ajuste_04(campos2)["valor"], 100.0)  # só sobrou 600 - 500


class HistoricoRedutorAbatidoPorImovel(unittest.TestCase):
    """`historico.redutor_abatido_por_imovel` — já abatido vem de notas AUTORIZADAS; cancelada e
    pendente não contam."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)
        self.empresa_id = "emp1"

    def tearDown(self):
        self._tmp.cleanup()

    def _registrar(self, **kw):
        base = {"lancamento_id": "lanc1", "competencia": "2026-11", "valor": 1000.0,
                "status": "emitida", "numero": 1, "serie": "1", "chave": "chave-1",
                "data_hora": "2026-11-05T10:00:00"}
        base.update(kw)
        historico.registrar(self.pasta, self.empresa_id, base)

    def test_nota_autorizada_conta(self):
        self._registrar(redutor_social=[{"imovel_chave": "end:ruaA100", "valor": 600.0}])
        totais = historico.redutor_abatido_por_imovel(self.pasta, self.empresa_id)
        self.assertEqual(totais[("end:ruaA100", "2026-11")], 600.0)

    def test_nota_pendente_nao_conta(self):
        self._registrar(status="pendente", redutor_social=[{"imovel_chave": "end:ruaA100", "valor": 600.0}])
        totais = historico.redutor_abatido_por_imovel(self.pasta, self.empresa_id)
        self.assertEqual(totais.get(("end:ruaA100", "2026-11"), 0.0), 0.0)

    def test_nota_cancelada_nao_conta(self):
        self._registrar(redutor_social=[{"imovel_chave": "end:ruaA100", "valor": 600.0}])
        self._registrar(status="cancelada")  # mesmo "chave", registro novo por cima (ver historico.registrar)
        totais = historico.redutor_abatido_por_imovel(self.pasta, self.empresa_id)
        self.assertEqual(totais.get(("end:ruaA100", "2026-11"), 0.0), 0.0)

    def test_duas_notas_autorizadas_somam(self):
        self._registrar(chave="chave-1", redutor_social=[{"imovel_chave": "end:ruaA100", "valor": 400.0}])
        self._registrar(chave="chave-2", lancamento_id="lanc2",
                         redutor_social=[{"imovel_chave": "end:ruaA100", "valor": 200.0}])
        totais = historico.redutor_abatido_por_imovel(self.pasta, self.empresa_id)
        self.assertEqual(totais[("end:ruaA100", "2026-11")], 600.0)


class ChaveImovel(unittest.TestCase):
    def test_cib_tem_prioridade(self):
        u = unidade(cib="ABC12345")
        self.assertEqual(es.chave_imovel_unidade(u), "cib:ABC12345")

    def test_sem_cib_usa_endereco_normalizado(self):
        u1 = unidade(logradouro="Rua Um", endereco_num="85")
        u1["endereco"]["complemento"] = "Fundo"
        u2 = dict(u1)
        u2["endereco"] = dict(u1["endereco"])
        u2["endereco"]["numero"] = "Nº 85"  # mesma pontuação variando, mesmo imóvel
        self.assertEqual(es.chave_imovel_unidade(u1), es.chave_imovel_unidade(u2))

    def test_enderecos_diferentes_geram_chaves_diferentes(self):
        u1 = unidade(logradouro="Rua Um", endereco_num="85")
        u2 = unidade(logradouro="Rua Dois", endereco_num="90")
        self.assertNotEqual(es.chave_imovel_unidade(u1), es.chave_imovel_unidade(u2))

    def test_sem_dado_nenhum_devolve_vazio(self):
        self.assertEqual(es.chave_imovel_unidade({"endereco": {}}), "")

    def test_mesmo_endereco_com_complemento_diferente_e_imovel_distinto(self):
        """Pedido do Analista (22/12/2026): mesma rua/número, complemento diferente (ex.: duas
        casas no mesmo terreno, "Fundo" x "Frente") são imóveis DIFERENTES - `_normalizar_endereco`
        já preserva o complemento de propósito (ver o comentário dela em config_schema.py)."""
        u_fundo = unidade(logradouro="Rua Um", endereco_num="85", complemento="Fundo")
        u_frente = unidade(logradouro="Rua Um", endereco_num="85", complemento="Frente")
        self.assertNotEqual(es.chave_imovel_unidade(u_fundo), es.chave_imovel_unidade(u_frente))


def _fake_dialogo_emissao(cfg: dict, tmp_pasta: Path):
    """Mesmo padrão de `tests/test_emissao_ui_versao_leiaute.py`: um `self` de mentira com só os
    atributos que `DialogoEmissao._transmitir_um` lê, sem abrir nenhuma janela Tk."""
    store = mock.MagicMock()
    store.pasta = tmp_pasta
    store.senha_da_empresa.return_value = "senha"
    fake = types.SimpleNamespace(
        emp={"id": "emp1", "nome": "ADGE SERVIÇOS LTDA", "cnpj": "11222333000181", "pfx": "x.pfx"},
        emissao_cfg=cfg, store=store,
        _status_transmissao={}, _atualizar_previa=lambda: None,
        _calibrador_lote=transmissao.CalibradorRelogioSefin(), _ultimo_dh_emi=None,
        _redutor_lote={})  # já inicializado como num lote de verdade (_transmitir_selecionados)
    fake._dh_emi_calculado = types.MethodType(emissao_ui.DialogoEmissao._dh_emi_calculado, fake)
    fake._montar_assinar_enviar = types.MethodType(emissao_ui.DialogoEmissao._montar_assinar_enviar, fake)
    return fake


def _item_imovel(valor: float, competencia: str, unidade_: dict) -> "previa.ItemPrevia":
    lanc = lancamento_imovel(valor, competencia, [unidade_])
    return previa.ItemPrevia(lancamento=lanc, tomador=None, perfil_id=PERFIL_IMOVEL["id"])


def _transmitir_lote_fake(fake, itens, sessao, resultados):
    """Roda `DialogoEmissao._transmitir_um` para cada item, na ordem, com os dublês padrão do
    arquivo de teste irmão (`test_emissao_ui_versao_leiaute.py`) e `transmissao.enviar` devolvendo
    `resultados[i]` pra nota `i`. Devolve a lista de `campos` (um por nota, na ordem) capturados
    bem antes de `montar_xml` serializar, pra inspecionar o ajuste "04" de cada um."""
    campos_capturados = []
    original = emissao_ui.dps.montar_xml

    def _espiao(campos, *a, **k):
        campos_capturados.append(campos)
        return original(campos, *a, **k)

    cfg_perfis = {"perfis": [PERFIL_IMOVEL]}
    with mock.patch.object(emissao_ui.DialogoConferenciaNota, "perguntar", return_value=True), \
         mock.patch.object(emissao_ui.dps, "montar_xml", side_effect=_espiao), \
         mock.patch.object(emissao_ui.assinatura, "assinar_dps", side_effect=lambda xml, *a, **k: xml), \
         mock.patch.object(emissao_ui.transmissao, "enviar", side_effect=resultados), \
         mock.patch.object(emissao_ui.historico, "registrar"), \
         mock.patch.object(emissao_ui.arquivo, "salvar_xml_emitido", return_value=("c.xml", "")):
        for item in itens:
            emissao_ui.DialogoEmissao._transmitir_um(fake, item, sessao=sessao,
                                                       ambiente=transmissao.TP_AMB_HOMOLOGACAO)
    return campos_capturados


class RedutorNoLoteDeTransmissao(unittest.TestCase):
    """Achado do Analista (22/12/2026): `self._redutor_lote` (`emissao_ui.py`) só pode ser
    consumido depois que a Sefin autoriza a nota - rejeitada/erro não pode tirar a cota do imóvel
    da nota seguinte do mesmo lote. Estes testes rodam `_transmitir_um` de verdade (com os mesmos
    dublês de rede/disco do arquivo irmão `test_emissao_ui_versao_leiaute.py`), não só a função
    pura `dps.montar_campos` - é essa integração que tinha o bug."""

    def setUp(self):
        self.tmp_pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def _cfg(self):
        cfg = empresa_emissao()
        cfg["perfis"] = [PERFIL_IMOVEL]
        return cfg

    def test_nota_rejeitada_no_lote_nao_consome_a_cota(self):
        fake = _fake_dialogo_emissao(self._cfg(), self.tmp_pasta)
        u = unidade()
        item1 = _item_imovel(1000.0, "2026-11", copia_unidade(u))
        item2 = _item_imovel(1000.0, "2026-11", copia_unidade(u))  # mesmo imóvel, mesmo mês
        resultados = [
            transmissao.ResultadoTransmissao(sucesso=False, erro="HTTP 400 — E0999: recusada pela Sefin"),
            transmissao.ResultadoTransmissao(sucesso=True, numero="2", chave="chave-2"),
        ]
        campos = _transmitir_lote_fake(fake, [item1, item2], mock.MagicMock(), resultados)
        self.assertEqual(len(campos), 2)
        # a 1ª tentativa recebeu o valor cheio (era a primeira do imóvel no mês)...
        self.assertEqual(ajuste_04(campos[0])["valor"], REDUTOR_VIGENTE)
        # ...e como ela foi REJEITADA, a 2ª (mesmo imóvel/mês) também recebe o valor cheio - a
        # reserva da 1ª nunca virou definitiva.
        self.assertEqual(ajuste_04(campos[1])["valor"], REDUTOR_VIGENTE)
        self.assertEqual(fake._status_transmissao[item1.lancamento.id], (False, resultados[0].erro))
        self.assertEqual(fake._status_transmissao[item2.lancamento.id], (True, ""))
        # ao final do lote, só a nota 2 (autorizada) ficou reservada no dict do lote.
        chave = es.chave_imovel_unidade(u)
        self.assertEqual(fake._redutor_lote, {(chave, "2026-11"): REDUTOR_VIGENTE})

    def test_nota_autorizada_no_lote_consome_a_cota_da_proxima(self):
        fake = _fake_dialogo_emissao(self._cfg(), self.tmp_pasta)
        u = unidade()
        item1 = _item_imovel(1000.0, "2026-11", copia_unidade(u))
        item2 = _item_imovel(1000.0, "2026-11", copia_unidade(u))  # mesmo imóvel, mesmo mês
        resultados = [
            transmissao.ResultadoTransmissao(sucesso=True, numero="1", chave="chave-1"),
            transmissao.ResultadoTransmissao(sucesso=True, numero="2", chave="chave-2"),
        ]
        campos = _transmitir_lote_fake(fake, [item1, item2], mock.MagicMock(), resultados)
        self.assertEqual(ajuste_04(campos[0])["valor"], REDUTOR_VIGENTE)
        # a 1ª foi autorizada e consumiu a cota inteira: a 2ª (mesmo imóvel/mês) não recebe mais nada.
        self.assertIsNone(ajuste_04(campos[1]))
        motivo = campos[1]["ibscbs"]["imovel"]["unidades"][0].get("_redutor_social_motivo", "")
        self.assertIn("esgotado", motivo)

    def test_imoveis_diferentes_no_mesmo_lote_nao_se_misturam(self):
        fake = _fake_dialogo_emissao(self._cfg(), self.tmp_pasta)
        item1 = _item_imovel(1000.0, "2026-11", unidade(logradouro="Rua A", endereco_num="100"))
        item2 = _item_imovel(1000.0, "2026-11", unidade(logradouro="Rua B", endereco_num="200"))
        resultados = [transmissao.ResultadoTransmissao(sucesso=True, numero="1", chave="chave-1"),
                      transmissao.ResultadoTransmissao(sucesso=True, numero="2", chave="chave-2")]
        campos = _transmitir_lote_fake(fake, [item1, item2], mock.MagicMock(), resultados)
        self.assertEqual(ajuste_04(campos[0])["valor"], REDUTOR_VIGENTE)
        self.assertEqual(ajuste_04(campos[1])["valor"], REDUTOR_VIGENTE)


if __name__ == "__main__":
    unittest.main()
