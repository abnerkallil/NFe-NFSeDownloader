"""Prova de Faca do DANFSe (ver adge_nf/danfse_prova_de_faca.py e
/mnt/project-files/plano_prova_de_faca.md, aprovado pela Gestão/Analista em
23/12/2026): `gerar_pdf_danfse()` já roda as duas conferências (vetorial + posição
de texto por célula) internamente, antes de gravar o PDF — se a geometria não
bater com o molde oficial vendorizado, `ErroProvaDeFaca` é levantada e o teste
falha. A classe `TestProvaDeFacaCasosDeBloco` cobre casos onde um bloco inteiro
muda de forma (suprimido, texto de ausência, cancelada/substituída, Simples
Nacional IBS/CBS, múltiplos imóveis) — não só o caminho feliz de um PDF completo.
A classe `TestProvaDeFacaDetectaRegressao` confere, com um registro de geometria
sintético (sem depender do reportlab), que a conferência REALMENTE barra cada
classe de regressão que a Prova de Faca foi feita para pegar — inclusive a classe
exata do bug original (respiro zero entre cabeçalho e Fornecedor)."""
import copy
import os
import tempfile
import unittest

from adge_nf import danfse, danfse_pdf
from adge_nf.danfse_prova_de_faca import ErroProvaDeFaca, conferir_vetorial, conferir_posicao_absoluta

_AQUI = os.path.dirname(__file__)
_FIXTURES = os.path.join(_AQUI, "fixtures")


def _ler(nome):
    with open(os.path.join(_FIXTURES, nome), encoding="utf-8") as f:
        return f.read()


def _gerar_tmp(campos) -> int:
    """Gera o PDF num arquivo temporário (passando pelas duas conferências da
    Prova de Faca dentro de `gerar_pdf_danfse`) e devolve o tamanho do arquivo."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        caminho = tmp.name
    try:
        danfse_pdf.gerar_pdf_danfse(campos, caminho)
        return os.path.getsize(caminho)
    finally:
        os.unlink(caminho)


class TestProvaDeFacaCasosDeBloco(unittest.TestCase):
    def setUp(self):
        if not os.path.exists(os.path.join(_FIXTURES, "nfse_padrao_real_amostra.xml")):
            self.skipTest("amostra real não disponível neste checkout (ver fixtures/)")
        self._especial = danfse.extrair_campos_danfse(_ler("nfse_especial_locacao_imovel.xml"))
        self._padrao = danfse.extrair_campos_danfse(_ler("nfse_padrao_real_amostra.xml"))

    def test_nota_minima(self):
        # Não confirmado em fonte oficial: não há, nas fixtures do projeto, um
        # XML de NFS-e completa (envelope <infNFSe>) com o mínimo de campos — só
        # a DPS "crua" (dps_minima_v102.xml), que extrair_campos_danfse não lê
        # (não é uma NFS-e, ValueError "tag infNFSe não encontrada"). A nota
        # mínima é construída removendo os blocos opcionais de uma fixture real
        # já confirmada, em vez de inventar um XML não confirmado.
        campos = copy.deepcopy(self._padrao)
        campos["tomador"] = {}
        campos["destinatario"] = {}
        campos["intermediario"] = {}
        campos["tributacao_federal"] = None
        campos["ibscbs"] = None
        campos["imoveis"] = []
        campos["bens_moveis"] = []
        campos["informacoes_complementares"] = None
        campos["totais_aproximados_tributos"] = None
        self.assertGreater(_gerar_tmp(campos), 1000)

    def test_nota_cheia_especial(self):
        self.assertGreater(_gerar_tmp(copy.deepcopy(self._especial)), 1000)

    def test_nota_cheia_padrao(self):
        self.assertGreater(_gerar_tmp(copy.deepcopy(self._padrao)), 1000)

    def test_sem_tomador(self):
        campos = copy.deepcopy(self._padrao)
        campos["tomador"] = {}
        self.assertGreater(_gerar_tmp(campos), 1000)

    def test_destinatario_e_proprio_tomador(self):
        campos = copy.deepcopy(self._especial)
        campos["destinatario"] = {}
        campos["destinatario_e_proprio_tomador"] = True
        self.assertGreater(_gerar_tmp(campos), 1000)

    def test_sem_intermediario(self):
        campos = copy.deepcopy(self._especial)
        campos["intermediario"] = {}
        self.assertGreater(_gerar_tmp(campos), 1000)

    def test_simples_nacional_ibscbs(self):
        campos = copy.deepcopy(self._especial)
        if not campos.get("ibscbs"):
            self.skipTest("fixture sem bloco ibscbs")
        campos["ibscbs"]["receita_bruta_sn"] = "1000.00"
        campos["ibscbs"]["aliq_total_ibs_sn"] = "1.5"
        campos["ibscbs"]["valor_apurado_ibs_sn"] = "15.00"
        campos["ibscbs"]["aliq_cbs_sn"] = "0.9"
        campos["ibscbs"]["valor_apurado_cbs_sn"] = "9.00"
        self.assertGreater(_gerar_tmp(campos), 1000)

    def test_multiplos_imoveis(self):
        campos = copy.deepcopy(self._especial)
        imoveis = campos.get("imoveis") or []
        if not imoveis:
            self.skipTest("fixture sem bloco de imóveis")
        campos["imoveis"] = [imoveis[0], copy.deepcopy(imoveis[0]), copy.deepcopy(imoveis[0])]
        self.assertGreater(_gerar_tmp(campos), 1000)

    def test_cancelada(self):
        campos = copy.deepcopy(self._padrao)
        campos["cancelada"] = True
        self.assertGreater(_gerar_tmp(campos), 1000)

    def test_substituida(self):
        campos = copy.deepcopy(self._padrao)
        campos["substituida_chave"] = "41137002212345678000190000000000009826120000000"
        self.assertGreater(_gerar_tmp(campos), 1000)


class TestProvaDeFacaDetectaRegressao(unittest.TestCase):
    """Registro de geometria sintético — testa `conferir_vetorial` isolada, sem
    depender do reportlab, para confirmar que cada classe de regressão listada
    no plano (`plano_prova_de_faca.md`, seção 3) é realmente barrada."""

    _MOLDURA_OK = {"tipo": "moldura", "x_mm": 3.0, "y_mm": 3.0, "largura_mm": 204.0, "altura_mm": 290.0}

    def test_respiro_zero_e_barrado(self):
        """A classe exata do bug original: header->Fornecedor sem o respiro de
        1mm, que fazia o destaque do bloco seguinte pintar por cima da linha
        divisória do bloco anterior."""
        registro = [self._MOLDURA_OK,
                    {"tipo": "transicao_bloco", "y_fim": 50.0, "y_proximo": 50.0, "respiro_mm": 0.0}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_destaque_largura_fora_da_grade_e_barrado(self):
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 3.0, "y_mm": 50.0, "largura_mm": 30.0,
                     "altura_mm": 6.0, "cor": 0.949, "origem": "Fornecedor"}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_destaque_coluna1_pintado_como_linha_inteira_e_barrado(self):
        """Regressão da suposição antiga (já corrigida): destaque do título
        cobrindo a linha inteira em vez de só a coluna 1."""
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 3.0, "y_mm": 50.0, "largura_mm": 204.0,
                     "altura_mm": 6.0, "cor": 0.949, "origem": "Fornecedor"}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_cor_fora_do_molde_e_barrada(self):
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 3.0, "y_mm": 50.0, "largura_mm": 51.0,
                     "altura_mm": 6.0, "cor": 0.82, "origem": "Fornecedor"}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_nenhuma_moldura_externa_e_barrado(self):
        registro = [{"tipo": "transicao_bloco", "y_fim": 50.0, "y_proximo": 51.0, "respiro_mm": 1.0}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_emitente_situacao_finalidade_restrito_a_coluna1_passa(self):
        # Abner (23/12/2026, revisão sobre app_grade_v4_padrao.png): o destaque
        # desta linha é restrito à coluna 1, como qualquer outro bloco col1 —
        # não há mais exceção de 153mm. Abner/Gestão/Analista (v9): o cinza
        # vazava à esquerda e ficava mais largo que o do Fornecedor — agora
        # usa a mesma regra geral de 47mm (coluna 1 com o recuo lateral
        # deliberado de 2mm), garantindo paridade exata com o Fornecedor.
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 5.0, "y_mm": 39.0, "largura_mm": 47.0,
                     "altura_mm": 8.0, "cor": 0.949, "origem": "_emitente_situacao_finalidade"}]
        conferir_vetorial(registro)  # não deve levantar

    def test_emitente_situacao_finalidade_com_153mm_e_barrado(self):
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 3.0, "y_mm": 39.0, "largura_mm": 153.0,
                     "altura_mm": 8.0, "cor": 0.949, "origem": "_emitente_situacao_finalidade"}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_geometria_valida_passa(self):
        # Abner/coordenador/Gestão/Analista (23/12/2026, v8): largura 47mm
        # (coluna 1 de 51mm com o recuo lateral deliberado de 2mm de cada
        # lado) — ver recuo_lateral_cinza_deliberado_mm no molde.
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 5.0, "y_mm": 50.0, "largura_mm": 47.0,
                     "altura_mm": 6.0, "cor": 0.949, "origem": "Fornecedor"},
                    {"tipo": "linha", "x_mm": 5.0, "y_mm": 56.0, "largura_mm": 200.0},
                    {"tipo": "transicao_bloco", "y_fim": 56.0, "y_proximo": 57.0, "respiro_mm": 1.0}]
        conferir_vetorial(registro)  # não deve levantar

    def test_destaque_coluna1_com_recuo_lateral_deliberado_passa(self):
        """Exceção deliberada do Abner (v8): o fundo cinza do título de bloco
        recua 2mm de cada lado da coluna 1 (47mm, não mais 51mm cheios)."""
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 5.0, "y_mm": 50.0, "largura_mm": 47.0,
                     "altura_mm": 6.0, "cor": 0.949, "origem": "Fornecedor"}]
        conferir_vetorial(registro)  # não deve levantar

    def test_faixa_topo_com_recuo_lateral_passa(self):
        """Abner/Gestão/Analista (v9): a faixa do topo (logo | aviso) recua
        2mm de cada lado (200mm, x=5,0), antes media a largura toda (204mm)
        flush nas duas bordas da moldura."""
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 5.0, "y_mm": 3.0, "largura_mm": 200.0,
                     "altura_mm": 11.6, "cor": 0.949, "origem": "_faixa_topo"}]
        conferir_vetorial(registro)  # não deve levantar

    def test_faixa_topo_flush_na_moldura_e_barrado(self):
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 3.0, "y_mm": 3.0, "largura_mm": 204.0,
                     "altura_mm": 11.6, "cor": 0.949, "origem": "_faixa_topo"}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_valor_liquido_ibscbs_com_recuo_lateral_passa(self):
        """Abner/Gestão/Analista (v9): recuo de 2mm (47mm), antes media 51mm
        flush na borda direita da moldura."""
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 158.0, "y_mm": 50.0, "largura_mm": 47.0,
                     "altura_mm": 6.7, "cor": 0.949, "origem": "_valor_liquido_ibscbs"}]
        conferir_vetorial(registro)  # não deve levantar

    def test_valor_liquido_ibscbs_flush_na_moldura_e_barrado(self):
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 156.0, "y_mm": 50.0, "largura_mm": 51.0,
                     "altura_mm": 6.7, "cor": 0.949, "origem": "_valor_liquido_ibscbs"}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)

    def test_destaque_coluna1_sem_recuo_lateral_e_barrado(self):
        """Regressão: depois da v8, o destaque de bloco col1 NÃO pode mais
        voltar a usar a coluna cheia (51mm) — isso reintroduziria a
        sobreposição da linha divisória que o Abner pediu para corrigir."""
        registro = [self._MOLDURA_OK,
                    {"tipo": "destaque", "x_mm": 3.0, "y_mm": 50.0, "largura_mm": 51.0,
                     "altura_mm": 6.0, "cor": 0.949, "origem": "Fornecedor"}]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_vetorial(registro)


class TestConferirPosicaoAbsoluta(unittest.TestCase):
    """`conferir_posicao_absoluta` (23/12/2026, pedido explícito do Abner: "a
    grade gerada precisa coincidir com a régua oficial") — molde sintético de 2
    ocorrências do mesmo rótulo, para confirmar que a checagem casa cada célula
    com a PRÓXIMA ocorrência na sequência (em ordem de documento), nunca com a
    primeira — a mesma classe de bug encontrado e corrigido nesta rodada
    (confusão entre o "CNPJ/CPF/NIF" do Fornecedor, em Y=44,8mm, e o do
    Adquirente, em Y=71,97mm)."""

    _CHAVE = "CHAVE-TESTE-0001"
    _MOLDE = {
        "chave_acesso": _CHAVE,
        "tolerancia_mm": 1.5,
        "sequencia_rotulo_top_mm": [
            ["CNPJ/CPF/NIF", 44.8],
            ["TELEFONE", 44.8],
            ["CNPJ/CPF/NIF", 71.97],
            ["TELEFONE", 71.97],
        ],
    }

    def _celula(self, rotulo, y_mm):
        return {"tipo": "celula", "rotulo": rotulo, "y_mm": y_mm}

    def test_chave_diferente_nao_roda_a_checagem(self):
        # Nenhuma nota além da medida (identificada pela chave) tem molde
        # absoluto vendorizado — a checagem não se aplica e não deve levantar,
        # mesmo com posições completamente erradas.
        registro = [self._celula("CNPJ/CPF/NIF", 999.0)]
        conferir_posicao_absoluta(registro, "OUTRA-CHAVE-QUALQUER", molde_absoluto=self._MOLDE)  # não deve levantar

    def test_ocorrencias_na_posicao_certa_passam(self):
        registro = [
            self._celula("CNPJ/CPF/NIF", 44.8),
            self._celula("TELEFONE", 44.8),
            self._celula("CNPJ/CPF/NIF", 71.97),
            self._celula("TELEFONE", 71.97),
        ]
        conferir_posicao_absoluta(registro, self._CHAVE, molde_absoluto=self._MOLDE)  # não deve levantar

    def test_segunda_ocorrencia_do_mesmo_rotulo_fora_da_posicao_e_barrada(self):
        """A classe exata do bug corrigido nesta rodada: o 2º "CNPJ/CPF/NIF"
        (Adquirente) tem Y diferente do 1º (Fornecedor) — casar pelo primeiro
        texto igual, sem avançar um ponteiro, mascarava esse erro."""
        registro = [
            self._celula("CNPJ/CPF/NIF", 44.8),
            self._celula("TELEFONE", 44.8),
            self._celula("CNPJ/CPF/NIF", 44.8),  # deveria estar em 71.97mm
            self._celula("TELEFONE", 71.97),
        ]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_posicao_absoluta(registro, self._CHAVE, molde_absoluto=self._MOLDE)

    def test_primeira_ocorrencia_fora_da_posicao_e_barrada(self):
        registro = [self._celula("CNPJ/CPF/NIF", 50.0)]
        with self.assertRaises(ErroProvaDeFaca):
            conferir_posicao_absoluta(registro, self._CHAVE, molde_absoluto=self._MOLDE)

    def test_dentro_da_tolerancia_passa(self):
        registro = [self._celula("CNPJ/CPF/NIF", 44.8 + 1.0)]
        conferir_posicao_absoluta(registro, self._CHAVE, molde_absoluto=self._MOLDE)  # não deve levantar


if __name__ == "__main__":
    unittest.main()
