"""Tela "Configurar para Emissão de Notas": regime da empresa, perfis de serviço e tomadores recorrentes.

Grava em `empresa["emissao"]` (ver `config_schema.py`). Não mexe na busca/download de notas nem em
`empresa["fiscal"]` (simulação de regimes), que são outras telas.
"""
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from .. import grafico, ui
from ..core import ErroAdge
from ..ui import P, Botao, Campo, Cartao, Chip, Interruptor, Modal, Rolavel, Segmentado, F, px, rotulo
from . import config_schema as es
from . import dados_oficiais as do
from . import tomadores_planilha as tpl


def caixa_texto(pai, altura=3, largura=40) -> tk.Frame:
    """Campo de texto multilinha. A moldura é o widget a posicionar; o Text fica em `.texto`."""
    moldura = tk.Frame(pai, bg=P.borda_forte, padx=1, pady=1)
    texto = tk.Text(moldura, height=altura, width=largura, relief="flat", bd=0, font=F(10), bg=P.campo, fg=P.texto,
                    insertbackground=P.texto, wrap="word", selectbackground=P.selecao, selectforeground=P.texto,
                    padx=px(8), pady=px(6))
    texto.pack(fill="both", expand=True)
    moldura.texto = texto
    return moldura


def inserir_marcador(texto_widget: tk.Text, marcador: str):
    texto_widget.insert("insert", marcador)
    texto_widget.focus_set()


def campo_rotulado(pai, row, texto, widget, dica="", col=0, columnspan=2):
    rotulo(pai, texto, 9, "bold", "suave").grid(row=row, column=col, sticky="w", pady=(10, 3), columnspan=columnspan)
    widget.grid(row=row + 1, column=col, sticky="ew", columnspan=columnspan)
    if dica:
        rotulo(pai, dica, 9, cor="suave").grid(row=row + 2, column=col, sticky="w", pady=(2, 0), columnspan=columnspan)
    return row + (3 if dica else 2)


def campo_busca(pai, variavel, funcao_busca, largura=40, linhas_lista=5, ao_escolher=None):
    """Campo de texto com busca embaixo, tipo o combo do portal: filtra as opções enquanto
    digita e clicar numa opção substitui o texto do campo por ela (código + descrição).
    `ao_escolher(texto_escolhido)`, se passado, roda depois de escolher uma opção da lista —
    usado para preencher outros campos sozinho (ex.: código IBGE ao escolher o município)."""
    moldura = tk.Frame(pai, bg=ui._bg(pai))
    campo = Campo(moldura, variavel, largura=largura)
    campo.pack(fill="x")
    lista = tk.Listbox(moldura, height=linhas_lista, font=F(9), relief="flat", bd=1, highlightthickness=1,
                       highlightbackground=P.borda_forte, bg=P.campo, fg=P.texto,
                       selectbackground=P.selecao, selectforeground=P.texto)

    def atualizar(*_a):
        texto = variavel.get()
        opcoes = funcao_busca(texto)
        lista.delete(0, "end")
        for o in opcoes:
            lista.insert("end", o)
        if opcoes:
            lista.pack(fill="x", pady=(2, 0))
        else:
            lista.pack_forget()

    def escolher(_e=None):
        sel = lista.curselection()
        if sel:
            escolhido = lista.get(sel[0])
            variavel.set(escolhido)
            lista.pack_forget()
            if ao_escolher:
                ao_escolher(escolhido)

    campo.entry.bind("<KeyRelease>", atualizar)
    campo.entry.bind("<FocusIn>", atualizar)
    lista.bind("<<ListboxSelect>>", escolher)
    moldura.campo = campo
    moldura.lista = lista
    return moldura


def caixa_aviso(pai, texto, largura=560):
    """Caixa amarela de aviso (nunca bloqueia salvar — é só pra chamar atenção)."""
    caixa = tk.Frame(pai, bg=P.aviso_fundo)
    rotulo(caixa, texto, 9, cor="aviso_texto", largura=px(largura), bg=P.aviso_fundo).pack(
        anchor="w", padx=px(10), pady=px(8))
    return caixa


# ============================================================================= perfil de serviço
class DialogoPerfilServico(Modal):
    def __init__(self, pai, perfil: dict, regime_empresa: str, outros_perfis: list | None = None):
        super().__init__(pai, "Perfil de serviço", largura=640, altura=760)
        self.resizable(True, True)
        self.minsize(px(560), px(520))
        self.resultado = None
        self.perfil = {**es.perfil_padrao(), **perfil, "issqn": {**es.issqn_padrao(), **perfil.get("issqn", {})},
                       "pis_cofins": {**es.pis_cofins_padrao(), **perfil.get("pis_cofins", {})},
                       "descricao": {**{"modo": "fixo", "texto": ""}, **perfil.get("descricao", {})},
                       "ibscbs": {**es.ibscbs_padrao(), **perfil.get("ibscbs", {})}}
        self.regime_empresa = regime_empresa
        self.regra_pis_cofins = es.pis_cofins_regra(regime_empresa)
        self.regra_issqn = es.issqn_regra(regime_empresa)
        # outros perfis da mesma empresa, pra "Copiar configuração de outro perfil" na aba IBS/CBS
        # (ex.: locação residencial e não residencial têm o mesmo IBS/CBS) — nunca inclui este perfil.
        self.outros_perfis = [o for o in (outros_perfis or []) if o.get("id") != self.perfil.get("id")]
        self._montar()
        self.bind("<Escape>", lambda *_: self.destroy())
        self.mostrar()

    def _montar(self):
        ui.titulo(self, "Perfil de serviço",
                  "Os dados que o portal da NFS-e Nacional pede para emitir notas deste tipo de serviço.").pack(anchor="w", pady=(0, 12))
        self.v_aba_perfil = tk.StringVar(value="dados")
        Segmentado(self, [("dados", "Dados do serviço"), ("ibscbs", "IBS/CBS")], self.v_aba_perfil,
                  self._trocar_aba_perfil).pack(anchor="w", pady=(0, 10))
        self.rolagem = Rolavel(self)
        self.rolagem.pack(fill="both", expand=True)
        corpo_raiz = self.rolagem.corpo
        self.f_aba_dados = tk.Frame(corpo_raiz, bg=P.fundo)
        self.f_aba_ibscbs = tk.Frame(corpo_raiz, bg=P.fundo)
        corpo = self.f_aba_dados
        p = self.perfil

        self.v_nome = tk.StringVar(value=p["nome"])
        self.v_ativo = tk.BooleanVar(value=p["ativo"])
        self.v_ctn = tk.StringVar(value=p["ctn"])
        self.v_nbs = tk.StringVar(value=p["nbs"])
        iq = p["issqn"]
        self.v_trib_issqn = tk.StringVar(value=es.TRIB_ISSQN[iq["trib_issqn"]])
        self.v_tp_ret_issqn = tk.StringVar(value=es.TP_RET_ISSQN[iq["tp_ret_issqn"]])
        pc = p["pis_cofins"]
        self.v_pc_incluir = tk.BooleanVar(value=pc["incluir"])
        self.v_pc_regime = tk.StringVar(value=es.PIS_COFINS_REGIMES.get(pc["regime"], es.PIS_COFINS_REGIMES["cumulativo"]))
        self.v_cst_pis = tk.StringVar(value=pc["cst_pis"])
        self.v_cst_cofins = tk.StringVar(value=pc["cst_cofins"])
        self.v_aliq_pis = tk.StringVar(value=self._pct_str(pc["aliquota_pis"]))
        self.v_aliq_cofins = tk.StringVar(value=self._pct_str(pc["aliquota_cofins"]))
        self.v_tp_ret_pc = tk.StringVar(value=es.TP_RET_PISCOFINS[pc["tp_ret_pis_cofins"]])
        self.v_desc_modo = tk.StringVar(value=p["descricao"]["modo"])

        cartao1 = Cartao(corpo)
        cartao1.pack(fill="x")
        g = cartao1.corpo
        g.columnconfigure(0, weight=1)
        rotulo(g, "Nome do perfil", 9, "bold", "suave").grid(row=0, column=0, sticky="w", pady=(0, 3))
        Campo(g, self.v_nome, largura=36).grid(row=1, column=0, sticky="ew")
        Interruptor(g, "Perfil ativo (aparece para escolha na emissão)", self.v_ativo).grid(row=2, column=0, sticky="w", pady=(10, 0))

        ui.secao(corpo, "Como o portal classifica o serviço").pack(anchor="w", pady=(16, 6))
        cartao2 = Cartao(corpo)
        cartao2.pack(fill="x")
        g2 = cartao2.corpo
        g2.columnconfigure(0, weight=1)
        r = campo_rotulado(g2, 0, "Código de Tributação Nacional (CTN)",
                           campo_busca(g2, self.v_ctn, do.buscar_ctn, largura=40),
                           "Busca pelo código ou por palavra da descrição, igual ao combo do portal.")
        self.l_alerta_ctn = caixa_aviso(g2, "")
        self.l_alerta_ctn.grid(row=r, column=0, sticky="ew", pady=(0, 8))
        self.l_alerta_ctn.grid_remove()
        r += 1
        r = campo_rotulado(g2, r, "Item da NBS correspondente ao serviço",
                           campo_busca(g2, self.v_nbs, do.buscar_nbs, largura=40),
                           "Sugestões a partir do Anexo VIII — ainda não é a lista oficial completa de NBS; "
                           "se o seu serviço não aparecer, copie do combo do portal mesmo assim.")
        if self.regra_issqn == "nao_aplica":
            rotulo(g2, "Empresa MEI: o ISS é o valor fixo do DAS-MEI — a nota não declara tributação por item.",
                  9, cor="suave", largura=px(560)).grid(row=r, column=0, sticky="w", pady=(10, 0))
        else:
            ttk.Combobox(g2, textvariable=self.v_trib_issqn, values=list(es.TRIB_ISSQN.values()), state="readonly",
                        width=30, font=F(10)).grid(row=r, column=0, sticky="w", pady=(10, 3))
            rotulo(g2, "Tributação do ISSQN (\"é caso de imunidade, exportação ou não incidência?\")", 9, cor="suave").grid(
                row=r + 1, column=0, sticky="w")
            self.cb_tp_ret_issqn = ttk.Combobox(g2, textvariable=self.v_tp_ret_issqn, values=list(es.TP_RET_ISSQN.values()),
                        state="readonly", width=30, font=F(10))
            self.cb_tp_ret_issqn.grid(row=r + 2, column=0, sticky="w", pady=(10, 3))
            rotulo(g2, "Retenção do ISSQN (bloqueado em \"Não retido\" quando não é operação tributável — regra oficial E0580)",
                  9, cor="suave", largura=px(560)).grid(row=r + 3, column=0, sticky="w")
            self.v_trib_issqn.trace_add("write", lambda *_: self._atualizar_tp_ret_issqn())
            self._atualizar_tp_ret_issqn()

        self.v_ctn.trace_add("write", lambda *_: self._atualizar_alerta_ctn())
        self._atualizar_alerta_ctn()
        self._secao_pis_cofins(corpo)
        self._secao_tributos_aproximados(corpo, p)
        self._secao_descricao(corpo, p)
        self._secao_info_complementares(corpo, p)
        self._secao_ibscbs(self.f_aba_ibscbs, p["ibscbs"])

        self.f_aba_dados.pack(fill="x")

        self.l_erro = rotulo(self, "", 10, cor="erro", largura=px(560))
        self.l_erro.pack(anchor="w", pady=(8, 0))
        lin = tk.Frame(self, bg=P.fundo)
        lin.pack(fill="x", pady=(8, 0))
        Botao(lin, "Cancelar", self.destroy).pack(side="right")
        Botao(lin, "Usar este perfil", self._salvar, estilo="primario").pack(side="right", padx=(0, 8))

    def _trocar_aba_perfil(self):
        aba = self.v_aba_perfil.get()
        (self.f_aba_dados.pack(fill="x") if aba == "dados" else self.f_aba_dados.pack_forget())
        (self.f_aba_ibscbs.pack(fill="x") if aba == "ibscbs" else self.f_aba_ibscbs.pack_forget())

    @staticmethod
    def _pct_str(v: float) -> str:
        return f"{v:.2f}".replace(".", ",") if v else ""

    def _secao_pis_cofins(self, corpo):
        ui.secao(corpo, "PIS/COFINS").pack(anchor="w", pady=(16, 6))
        if self.regra_pis_cofins == "proibido":
            cartao = Cartao(corpo, pad=12)
            cartao.pack(fill="x")
            rotulo(cartao.corpo, "Empresa MEI: a NFS-e não leva grupo de PIS/COFINS.", 10, cor="suave").pack(anchor="w")
            return
        cartao = Cartao(corpo)
        cartao.pack(fill="x")
        g = cartao.corpo
        g.columnconfigure(0, weight=1)
        obrigatorio = self.regra_pis_cofins == "obrigatorio"
        chk = Interruptor(g, "Incluir PIS/COFINS nesta nota" + (" (obrigatório neste regime)" if obrigatorio else ""),
                          self.v_pc_incluir, self._atualizar_pis_cofins)
        chk.grid(row=0, column=0, sticky="w")
        if obrigatorio:
            self.v_pc_incluir.set(True)
            chk.desabilitar(True)
        self.f_pc = tk.Frame(g, bg=P.superficie)
        self.f_pc.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.f_pc.columnconfigure(0, weight=1)
        self.f_pc.columnconfigure(1, weight=1)
        ttk.Combobox(self.f_pc, textvariable=self.v_pc_regime, values=list(es.PIS_COFINS_REGIMES.values()),
                    state="readonly", width=18, font=F(10)).grid(row=0, column=0, sticky="w", pady=(0, 8))
        linha1 = tk.Frame(self.f_pc, bg=P.superficie)
        linha1.grid(row=1, column=0, columnspan=2, sticky="ew")
        rotulo(linha1, "CST PIS", 9, cor="suave").pack(anchor="w")
        Campo(linha1, self.v_cst_pis, largura=10).pack(anchor="w", pady=(2, 8))
        rotulo(linha1, "CST COFINS", 9, cor="suave").pack(anchor="w")
        Campo(linha1, self.v_cst_cofins, largura=10).pack(anchor="w", pady=(2, 8))
        rotulo(linha1, "Alíquota PIS (%)", 9, cor="suave").pack(anchor="w")
        Campo(linha1, self.v_aliq_pis, largura=10).pack(anchor="w", pady=(2, 8))
        rotulo(linha1, "Alíquota COFINS (%)", 9, cor="suave").pack(anchor="w")
        Campo(linha1, self.v_aliq_cofins, largura=10).pack(anchor="w", pady=(2, 0))
        rotulo(linha1, "Retenção de PIS/COFINS/CSLL", 9, cor="suave").pack(anchor="w")
        ttk.Combobox(linha1, textvariable=self.v_tp_ret_pc, values=list(es.TP_RET_PISCOFINS.values()), state="readonly",
                    width=38, font=F(10)).pack(anchor="w", pady=(2, 0))
        rotulo(g, "CST do PIS/COFINS: 2 dígitos (00-09, 49-56, 60-67, 70-75, 98 ou 99 — lista fechada do XSD).",
              9, cor="suave", largura=px(560)).grid(row=2, column=0, sticky="w", pady=(8, 0))
        self._atualizar_pis_cofins()
        self.v_pc_regime.trace_add("write", lambda *_: self._sugerir_cst_cumulativo())
        self._sugerir_cst_cumulativo()

    def _sugerir_cst_cumulativo(self):
        """No regime Cumulativo, o CST 01 ("Operação Tributável com Alíquota Básica") é o mais comum —
        sugere nos dois campos quando ainda estiverem vazios, sem sobrescrever o que já foi digitado."""
        if self.v_pc_regime.get() != es.PIS_COFINS_REGIMES["cumulativo"]:
            return
        if not self.v_cst_pis.get().strip():
            self.v_cst_pis.set("01")
        if not self.v_cst_cofins.get().strip():
            self.v_cst_cofins.set("01")

    def _atualizar_pis_cofins(self):
        estado = "normal" if self.v_pc_incluir.get() else "disabled"
        for w in self.f_pc.winfo_children():
            self._definir_estado(w, estado)

    def _definir_estado(self, w, estado):
        try:
            w.configure(state=estado)
        except tk.TclError:
            pass
        for filho in w.winfo_children():
            self._definir_estado(filho, estado)

    def _secao_tributos_aproximados(self, corpo, p):
        """Override por perfil do `trib/totTrib` (Lei 12.741/2012) — pedido do Abner em 22/12/2026.
        Só faz sentido pra quem não é MEI nem optante do Simples (mesmas regras E0710/E0712/E0713
        que o campo equivalente a nível de empresa, em `DialogoConfiguracaoEmissao`); em branco =
        herda o padrão da empresa (`es.percentuais_tributos_aproximados`)."""
        if self.regra_pis_cofins == "proibido" or self.regime_empresa == "simples":
            return
        ui.secao(corpo, "Tributos aproximados deste perfil (Lei 12.741/2012)").pack(anchor="w", pady=(16, 6))
        cartao = Cartao(corpo)
        cartao.pack(fill="x")
        g = cartao.corpo
        self.v_pct_trib_federal_perfil = tk.StringVar(value=self._pct_str(p.get("percentual_tributos_federais")))
        self.v_pct_trib_estadual_perfil = tk.StringVar(value=self._pct_str(p.get("percentual_tributos_estaduais")))
        self.v_pct_trib_municipal_perfil = tk.StringVar(value=self._pct_str(p.get("percentual_tributos_municipais")))
        rotulo(g, "Deixe em branco para herdar o padrão da empresa. Preencha só quando este serviço "
                  "tiver uma presunção de lucro diferente (ex.: transporte 16%, revenda 8%, em vez "
                  "dos 32% de serviços em geral — Lei 9.249/1995 art. 15 §1º).",
              9, cor="suave", largura=px(560)).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        rotulo(g, "Federal (%)", 9, cor="suave").grid(row=1, column=0, sticky="w")
        rotulo(g, "Estadual (%)", 9, cor="suave").grid(row=1, column=1, sticky="w", padx=(10, 0))
        rotulo(g, "Municipal (%)", 9, cor="suave").grid(row=1, column=2, sticky="w", padx=(10, 0))
        Campo(g, self.v_pct_trib_federal_perfil, largura=10).grid(row=2, column=0, sticky="w")
        Campo(g, self.v_pct_trib_estadual_perfil, largura=10).grid(row=2, column=1, sticky="w", padx=(10, 0))
        Campo(g, self.v_pct_trib_municipal_perfil, largura=10).grid(row=2, column=2, sticky="w", padx=(10, 0))

    def _coletar_tributos_aproximados_perfil(self) -> dict:
        """`None` quando o campo está em branco (herda da empresa); os 3 campos só existem quando
        `_secao_tributos_aproximados` os montou (MEI/Simples não têm esta seção). Trava 0-100% via
        `es.validar_percentual_tributo_aproximado`, igual à alíquota de PIS/COFINS (ver `_salvar`),
        por pedido do Analista em 22/12/2026."""
        def _lido(var):
            if not hasattr(self, var):
                return None
            txt = getattr(self, var).get().strip()
            return grafico.parse_brl(txt) if txt else None
        resultado = {chave: _lido(f"v_pct_trib_{sufixo}_perfil")
                     for chave, sufixo in (("percentual_tributos_federais", "federal"),
                                            ("percentual_tributos_estaduais", "estadual"),
                                            ("percentual_tributos_municipais", "municipal"))}
        for chave, valor in resultado.items():
            es.validar_percentual_tributo_aproximado(chave, valor)
        return resultado

    def _atualizar_tp_ret_issqn(self):
        """RN oficial E0580: não é permitido haver retenção do ISSQN quando o serviço não é
        operação tributável (imunidade, exportação ou não incidência) — força "Não retido" e
        trava o campo nesses casos."""
        if not hasattr(self, "cb_tp_ret_issqn"):
            return
        tributavel = self.v_trib_issqn.get() == es.TRIB_ISSQN[1]
        if not tributavel:
            self.v_tp_ret_issqn.set(es.TP_RET_ISSQN[1])
        self.cb_tp_ret_issqn.configure(state="readonly" if tributavel else "disabled")

    def _atualizar_alerta_ctn(self):
        """Três avisos independentes, nenhum bloqueia salvar: (1) código fora da tabela local
        (`do.aviso_ctn_fora_da_tabela` — E0310 virou aviso, não trava, por pedido do Abner em
        22/12/2026); (2) o CTN escolhido costuma ser do Simples Nacional (ou impeditivo a ele) e a
        empresa está noutro regime (`do.alerta_ctn_regime`); (3) "Operação com bem imóvel" ligado
        com um CTN fora do subitem 99.03 (`do.aviso_imovel_exige_ctn_9903` — E0936/E0937 repassados
        pelo coordenador em 22/12/2026, NÃO CONFIRMADO no texto oficial nesta sessão). Mostra todos,
        um embaixo do outro, quando valem ao mesmo tempo. `v_ibscbs_imovel` ainda não existe na
        primeira chamada (a aba CTN é montada antes da aba IBS/CBS) — daí o `getattr`."""
        imovel_ligado = getattr(self, "v_ibscbs_imovel", None)
        avisos = [a for a in (do.aviso_ctn_fora_da_tabela(self.v_ctn.get()),
                               do.alerta_ctn_regime(self.v_ctn.get(), self.regime_empresa),
                               do.aviso_imovel_exige_ctn_9903(self.v_ctn.get(), bool(imovel_ligado and imovel_ligado.get()))) if a]
        for w in self.l_alerta_ctn.winfo_children():
            w.destroy()
        if avisos:
            for aviso in avisos:
                rotulo(self.l_alerta_ctn, aviso, 9, cor="aviso_texto", largura=px(540), bg=P.aviso_fundo).pack(
                    anchor="w", padx=px(10), pady=px(8))
            self.l_alerta_ctn.grid()
        else:
            self.l_alerta_ctn.grid_remove()

    def _secao_descricao(self, corpo, p):
        ui.secao(corpo, "Descrição do serviço").pack(anchor="w", pady=(16, 6))
        cartao = Cartao(corpo)
        cartao.pack(fill="x")
        g = cartao.corpo
        ui.radio(g, "Texto fixo (igual todo mês)", "fixo", self.v_desc_modo).pack(anchor="w")
        ui.radio(g, "Trocar {MES} e {ANO} pela competência a cada emissão", "mes_ano", self.v_desc_modo).pack(anchor="w", pady=(2, 8))
        self.caixa_desc = caixa_texto(g, altura=3, largura=50)
        self.caixa_desc.texto.insert("1.0", p["descricao"]["texto"])
        self.caixa_desc.pack(fill="x")
        marc = tk.Frame(g, bg=P.superficie)
        marc.pack(anchor="w", pady=(6, 0))
        rotulo(marc, "Inserir:", 9, cor="suave").pack(side="left", padx=(0, 6))
        for m in es.MARCADORES:
            Botao(marc, m, lambda m=m: inserir_marcador(self.caixa_desc.texto, m), estilo="suave", pady=4).pack(side="left", padx=(0, 6))

    def _secao_info_complementares(self, corpo, p):
        ui.secao(corpo, "Informações complementares").pack(anchor="w", pady=(16, 6))
        cartao = Cartao(corpo)
        cartao.pack(fill="x")
        self.caixa_info = caixa_texto(cartao.corpo, altura=3, largura=50)
        self.caixa_info.texto.insert("1.0", p["informacoes_complementares"])
        self.caixa_info.pack(fill="x")

    # ---- aba IBS/CBS (Etapa 4.2): mesma configuração em toda nota deste perfil
    def _secao_ibscbs(self, corpo, ib):
        self.v_ibscbs_incluir = tk.BooleanVar(value=ib.get("incluir", False))
        self.v_ibscbs_cclasstrib = tk.StringVar(value=ib.get("cclasstrib", ""))
        self.v_ibscbs_ind_dest = tk.BooleanVar(value=ib.get("ind_dest", False))
        self.v_ibscbs_dest_nome = tk.StringVar(value=ib.get("dest_nome", ""))
        self.v_ibscbs_dest_doc = tk.StringVar(value=ib.get("dest_documento", ""))
        self.v_ibscbs_imovel = tk.BooleanVar(value=ib.get("imovel", False))

        cartao0 = Cartao(corpo)
        cartao0.pack(fill="x")
        g0 = cartao0.corpo
        g0.columnconfigure(0, weight=1)
        rotulo(g0, "IBS/CBS (reforma tributária)", 12, "bold", "verde_escuro").grid(row=0, column=0, sticky="w")
        rotulo(g0, "Mesmos códigos (cClassTrib, indicador de operação, imóvel) em toda nota lançada "
                   "com este perfil; o lançamento manual continua editável nota a nota. Os dados do "
                   "imóvel em si (endereço, inscrição, CIB, copropriedade) ficam no cadastro do "
                   "cliente, não aqui — cada imóvel é um cadastro próprio.",
              10, cor="suave", largura=px(560)).grid(row=1, column=0, sticky="w", pady=(4, 10))
        if self.outros_perfis:
            Botao(g0, "Copiar configuração de outro perfil", self._copiar_ibscbs_de_outro, estilo="suave").grid(
                row=2, column=0, sticky="w", pady=(0, 10))
        Interruptor(g0, "Este perfil tem IBS/CBS a declarar", self.v_ibscbs_incluir, self._atualizar_ibscbs).grid(
            row=3, column=0, sticky="w")

        self.f_ibscbs_corpo = tk.Frame(corpo, bg=P.fundo)
        self.f_ibscbs_corpo.pack(fill="x", pady=(10, 0))
        g = self.f_ibscbs_corpo
        g.columnconfigure(0, weight=1)
        g.columnconfigure(1, weight=1)
        rotulo(g, "Tributação do IBS/CBS", 9, "bold", "suave").grid(row=0, column=0, columnspan=2, sticky="w")
        campo_rotulado(g, 1, "cClassTrib", campo_busca(g, self.v_ibscbs_cclasstrib, do.buscar_cclasstrib, largura=40,
                       ao_escolher=self._ao_escolher_cclasstrib), col=0, columnspan=2,
                       dica="Sugestão vem do Anexo VIII da Receita (referência não oficial) a partir do NBS deste "
                            "perfil; sempre editável. O CST correspondente é preenchido sozinho.")
        self.l_ibscbs_sugestao = rotulo(g, "", 9, cor="suave", largura=px(560))
        self.l_ibscbs_sugestao.grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 10))

        Interruptor(g, "Destinatário diferente do tomador", self.v_ibscbs_ind_dest, self._atualizar_ibscbs_dest).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.f_ibscbs_dest = tk.Frame(g, bg=P.superficie)
        self.f_ibscbs_dest.grid(row=5, column=0, columnspan=2, sticky="ew")
        self.f_ibscbs_dest.columnconfigure(0, weight=1)
        self.f_ibscbs_dest.columnconfigure(1, weight=1)
        campo_rotulado(self.f_ibscbs_dest, 0, "Nome do destinatário", Campo(self.f_ibscbs_dest, self.v_ibscbs_dest_nome, largura=30), col=0, columnspan=1)
        campo_rotulado(self.f_ibscbs_dest, 0, "CPF ou CNPJ", Campo(self.f_ibscbs_dest, self.v_ibscbs_dest_doc, largura=22), col=1, columnspan=1)

        Interruptor(g, "Operação com bem imóvel (ex.: locação) — necessário para o redutor social",
                   self.v_ibscbs_imovel, self._atualizar_alerta_ctn).grid(row=6, column=0, columnspan=2, sticky="w", pady=(10, 4))
        rotulo(g, "Endereço, inscrição imobiliária, CIB e copropriedade ficam no cadastro do cliente "
                  "(tomador) que casar com cada nota.", 9, cor="suave", largura=px(520)).grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(0, 4))

        if self.v_ibscbs_cclasstrib.get():
            self._ao_escolher_cclasstrib()
        self._atualizar_ibscbs()
        self._atualizar_ibscbs_dest()

    @staticmethod
    def _num_str(v) -> str:
        if v in (None, ""):
            return ""
        try:
            return f"{float(v):g}".replace(".", ",")
        except (TypeError, ValueError):
            return str(v)

    def _atualizar_ibscbs(self):
        estado = "normal" if self.v_ibscbs_incluir.get() else "disabled"
        for w in self.f_ibscbs_corpo.winfo_children():
            self._definir_estado(w, estado)

    def _ao_escolher_cclasstrib(self):
        reg = do.cclasstrib_por_texto_formatado(self.v_ibscbs_cclasstrib.get())
        if not reg:
            self.l_ibscbs_sugestao.configure(text="")
            return
        info = do.info_legal_cclasstrib(reg["cclasstrib"])
        partes = [f"CST: {reg['cst']}"]
        if info.get("p_red_ibs") or info.get("p_red_cbs"):
            partes.append(f"Redução: IBS {info.get('p_red_ibs', 0)}% / CBS {info.get('p_red_cbs', 0)}%")
        if info.get("link_lei"):
            partes.append(f"Base legal: {info['link_lei']}")
        self.l_ibscbs_sugestao.configure(text=" — ".join(partes))

    def _atualizar_ibscbs_dest(self):
        (self.f_ibscbs_dest.grid if self.v_ibscbs_ind_dest.get() else self.f_ibscbs_dest.grid_remove)()

    def _copiar_ibscbs_de_outro(self):
        d = _DialogoEscolherPerfilParaCopiar(self, self.outros_perfis, self._recarregar_ibscbs_de_perfil)
        self.wait_window(d)
        self.grab_set()

    def _recarregar_ibscbs_de_perfil(self, perfil_origem: dict):
        ib = es.copiar_ibscbs(perfil_origem.get("ibscbs"))
        self.v_ibscbs_incluir.set(ib.get("incluir", False))
        self.v_ibscbs_cclasstrib.set(ib.get("cclasstrib", ""))
        self.v_ibscbs_ind_dest.set(ib.get("ind_dest", False))
        self.v_ibscbs_dest_nome.set(ib.get("dest_nome", ""))
        self.v_ibscbs_dest_doc.set(ib.get("dest_documento", ""))
        self.v_ibscbs_imovel.set(ib.get("imovel", False))
        self._ao_escolher_cclasstrib()
        self._atualizar_ibscbs()
        self._atualizar_ibscbs_dest()

    def _coletar_ibscbs(self) -> dict:
        return {
            "incluir": self.v_ibscbs_incluir.get(),
            "cclasstrib": self.v_ibscbs_cclasstrib.get().strip(),
            "ind_dest": self.v_ibscbs_ind_dest.get(),
            "dest_nome": self.v_ibscbs_dest_nome.get().strip(),
            "dest_documento": self.v_ibscbs_dest_doc.get().strip(),
            "imovel": self.v_ibscbs_imovel.get(),
        }

    def _salvar(self):
        nome = self.v_nome.get().strip()
        if not nome:
            self.l_erro.config(text="Dê um nome para o perfil (ex.: \"Locação residencial\").")
            return
        ctn, nbs = self.v_ctn.get().strip(), self.v_nbs.get().strip()
        if not ctn or not nbs:
            self.l_erro.config(text="Informe pelo menos o CTN e o NBS.")
            return
        try:
            aliq_pis = grafico.parse_brl(self.v_aliq_pis.get()) if hasattr(self, "v_aliq_pis") else 0.0
            aliq_cofins = grafico.parse_brl(self.v_aliq_cofins.get()) if hasattr(self, "v_aliq_cofins") else 0.0
        except ValueError as e:
            self.l_erro.config(text=str(e))
            return
        try:
            tributos_aproximados_perfil = self._coletar_tributos_aproximados_perfil()
        except ValueError as e:
            self.l_erro.config(text=str(e))
            return
        if self.regra_pis_cofins != "proibido" and self.v_pc_incluir.get():
            if not (0 <= aliq_pis <= 100) or not (0 <= aliq_cofins <= 100):
                self.l_erro.config(text="Alíquota de PIS/COFINS tem que estar entre 0% e 100% (regra do leiaute E0686/E0692).")
                return
            for rotulo_cst, cst in (("PIS", self.v_cst_pis.get().strip()), ("COFINS", self.v_cst_cofins.get().strip())):
                if cst and cst not in es.CST_PISCOFINS_VALIDOS:
                    self.l_erro.config(text=f"CST do {rotulo_cst} \"{cst}\" não existe (lista fechada do XSD oficial). "
                                             "Veja a dica abaixo do campo.")
                    return
        nome_para_chave_pc = {v: k for k, v in es.PIS_COFINS_REGIMES.items()}
        nome_para_trib_issqn = {v: k for k, v in es.TRIB_ISSQN.items()}
        nome_para_tp_ret_issqn = {v: k for k, v in es.TP_RET_ISSQN.items()}
        nome_para_tp_ret_pc = {v: k for k, v in es.TP_RET_PISCOFINS.items()}
        self.perfil.update({
            "nome": nome, "ativo": self.v_ativo.get(), "ctn": ctn, "nbs": nbs,
            "descricao": {"modo": self.v_desc_modo.get(), "texto": self.caixa_desc.texto.get("1.0", "end-1c")},
            "informacoes_complementares": self.caixa_info.texto.get("1.0", "end-1c"),
            **tributos_aproximados_perfil,
        })
        if self.regra_issqn != "nao_aplica":
            self.perfil["issqn"] = {
                "trib_issqn": nome_para_trib_issqn.get(self.v_trib_issqn.get(), 1),
                "tp_ret_issqn": nome_para_tp_ret_issqn.get(self.v_tp_ret_issqn.get(), 1),
            }
        else:
            self.perfil["issqn"] = es.issqn_padrao()
        if self.regra_pis_cofins != "proibido":
            self.perfil["pis_cofins"] = {
                "incluir": self.v_pc_incluir.get() or self.regra_pis_cofins == "obrigatorio",
                "regime": nome_para_chave_pc.get(self.v_pc_regime.get(), "cumulativo"),
                "cst_pis": self.v_cst_pis.get().strip(), "cst_cofins": self.v_cst_cofins.get().strip(),
                "aliquota_pis": aliq_pis, "aliquota_cofins": aliq_cofins,
                "tp_ret_pis_cofins": nome_para_tp_ret_pc.get(self.v_tp_ret_pc.get(), 0),
            }
        else:
            self.perfil["pis_cofins"] = es.pis_cofins_padrao()
        self.perfil["ibscbs"] = self._coletar_ibscbs()
        self.resultado = self.perfil
        self.destroy()


# ============================================================= escolher perfil para copiar IBS/CBS
class _DialogoEscolherPerfilParaCopiar(Modal):
    """Lista enxuta pra "Copiar configuração de outro perfil" na aba IBS/CBS — útil entre perfis
    parecidos (ex.: locação residencial e não residencial)."""
    def __init__(self, pai, perfis: list, ao_escolher):
        super().__init__(pai, "Copiar de outro perfil", largura=420, altura=360)
        self.resizable(True, True)
        self.perfis = perfis
        self.ao_escolher = ao_escolher
        self._montar()
        self.bind("<Escape>", lambda *_: self.destroy())
        self.mostrar()

    def _montar(self):
        ui.titulo(self, "Copiar configuração de outro perfil",
                  "A configuração de IBS/CBS deste perfil será substituída pela do perfil escolhido.").pack(
            anchor="w", pady=(0, 12))
        rolagem = Rolavel(self)
        rolagem.pack(fill="both", expand=True)
        corpo = rolagem.corpo
        if not self.perfis:
            rotulo(corpo, "Não há outro perfil cadastrado nesta empresa.", 10, cor="suave").pack(anchor="w")
        for p in self.perfis:
            ib = p.get("ibscbs") or {}
            situacao = "com IBS/CBS" if ib.get("incluir") else "sem IBS/CBS"
            linha = Cartao(corpo, pad=10)
            linha.pack(fill="x", pady=(0, 6))
            lc = linha.corpo
            rotulo(lc, p.get("nome") or "(sem nome)", 10, "bold").pack(anchor="w")
            rotulo(lc, situacao, 9, cor="suave").pack(anchor="w", pady=(2, 6))
            Botao(lc, "Usar esta configuração", lambda p=p: self._escolher(p), estilo="suave").pack(anchor="w")
        lin = tk.Frame(self, bg=P.fundo)
        lin.pack(fill="x", pady=(8, 0))
        Botao(lin, "Cancelar", self.destroy).pack(side="right")

    def _escolher(self, perfil):
        self.ao_escolher(perfil)
        self.destroy()


# ============================================================================= tomador recorrente
class DialogoTomador(Modal):
    def __init__(self, pai, tomador: dict, perfis: list, identificacao_padrao_empresa: str = "documento"):
        super().__init__(pai, "Tomador recorrente", largura=560, altura=720)
        self.resizable(True, True)
        self.minsize(px(500), px(520))
        self.resultado = None
        self.perfis = perfis
        self.identificacao_padrao_empresa = identificacao_padrao_empresa
        self.tomador = {**es.tomador_padrao(), **tomador,
                        "endereco": {**es.endereco_padrao(), **tomador.get("endereco", {})},
                        "imovel": {**es.imovel_padrao(), **tomador.get("imovel", {})},
                        "descricao": {**{"modo": "herdar", "texto": ""}, **tomador.get("descricao", {})},
                        "informacoes_complementares": {**{"modo": "herdar", "texto": ""}, **tomador.get("informacoes_complementares", {})}}
        self._montar()
        self.bind("<Escape>", lambda *_: self.destroy())
        self.mostrar()

    def _montar(self):
        ui.titulo(self, "Tomador recorrente",
                  "Quando uma nota bater com este cadastro (pelo documento, nome ou endereço), o perfil é aplicado sozinho."
                  ).pack(anchor="w", pady=(0, 12))
        self.rolagem = Rolavel(self)
        self.rolagem.pack(fill="both", expand=True)
        corpo = self.rolagem.corpo
        t = self.tomador
        e = t["endereco"]
        im = t["imovel"]
        self.v_nome = tk.StringVar(value=t["nome"])
        self.v_doc = tk.StringVar(value=t["documento"])
        self.v_telefone = tk.StringVar(value=t.get("telefone", ""))
        self.v_email = tk.StringVar(value=t.get("email", ""))
        self.v_identificacao = tk.StringVar(value=es.TOMADOR_IDENTIFICACAO_MODOS[t["modo_identificacao"]])
        self.v_cep = tk.StringVar(value=e["cep"])
        self.v_logradouro = tk.StringVar(value=e["logradouro"])
        self.v_numero = tk.StringVar(value=e["numero"])
        self.v_complemento = tk.StringVar(value=e["complemento"])
        self.v_bairro = tk.StringVar(value=e["bairro"])
        self.v_end_municipio = tk.StringVar(value=e["municipio"])
        self.v_end_uf = tk.StringVar(value=e["uf"])
        self.v_end_ibge = tk.StringVar(value=e["codigo_municipio_ibge"])
        self.v_imovel_insc = tk.StringVar(value=im.get("inscricao_imobiliaria", ""))
        self.v_imovel_cib = tk.StringVar(value=im.get("cib", ""))
        self.v_imovel_cop = tk.StringVar(value=self._num_str(im.get("copropriedade", 100.0)))
        self.v_ativo = tk.BooleanVar(value=t["ativo"])
        nomes_perfis = ["(usar o perfil padrão da empresa)"] + [p["nome"] or "(sem nome)" for p in self.perfis]
        self._id_por_nome = {p["nome"] or "(sem nome)": p["id"] for p in self.perfis}
        atual = next((p["nome"] or "(sem nome)" for p in self.perfis if p["id"] == t.get("perfil_id")), nomes_perfis[0])
        self.v_perfil = tk.StringVar(value=atual)
        self.v_desc_modo = tk.StringVar(value=t["descricao"]["modo"])
        self.v_info_modo = tk.StringVar(value=t["informacoes_complementares"]["modo"])

        cartao = Cartao(corpo)
        cartao.pack(fill="x")
        g = cartao.corpo
        g.columnconfigure(0, weight=1)
        g.columnconfigure(1, weight=1)
        campo_rotulado(g, 0, "Nome", Campo(g, self.v_nome, largura=40))
        campo_rotulado(g, 3, "CPF ou CNPJ", Campo(g, self.v_doc, largura=22), col=0, columnspan=1)
        r = campo_rotulado(g, 3, "Telefone (opcional)", Campo(g, self.v_telefone, largura=18), col=1, columnspan=1)
        campo_rotulado(g, r, "E-mail (opcional)", Campo(g, self.v_email, largura=40))
        r += 3
        rotulo(g, "Como identificar este tomador na nota", 9, "bold", "suave").grid(row=r, column=0, sticky="w", pady=(10, 3))
        ttk.Combobox(g, textvariable=self.v_identificacao, values=list(es.TOMADOR_IDENTIFICACAO_MODOS.values()),
                    state="readonly", width=48, font=F(10)).grid(row=r + 1, column=0, sticky="ew")
        padrao_nome = es.MODOS_IDENTIFICACAO[self.identificacao_padrao_empresa]
        rotulo(g, f"Padrão da empresa hoje: {padrao_nome}", 9, cor="suave", largura=px(480)).grid(
            row=r + 2, column=0, sticky="w", pady=(2, 0))
        r += 3
        rotulo(g, "Perfil de serviço deste tomador", 9, "bold", "suave").grid(row=r, column=0, sticky="w", pady=(10, 3))
        ttk.Combobox(g, textvariable=self.v_perfil, values=nomes_perfis, state="readonly", width=34, font=F(10)).grid(
            row=r + 1, column=0, sticky="ew")
        Interruptor(g, "Tomador ativo (entra no casamento automático)", self.v_ativo).grid(row=r + 2, column=0, sticky="w", pady=(10, 0))

        ui.secao(corpo, "Endereço completo (obrigatório quando a identificação é por endereço)").pack(anchor="w", pady=(16, 6))
        cartao_end = Cartao(corpo)
        cartao_end.pack(fill="x")
        ge = cartao_end.corpo
        ge.columnconfigure(0, weight=1)
        ge.columnconfigure(1, weight=1)
        campo_rotulado(ge, 0, "CEP", Campo(ge, self.v_cep, largura=12), col=0, columnspan=1)
        campo_rotulado(ge, 0, "Número", Campo(ge, self.v_numero, largura=12), col=1, columnspan=1)
        campo_rotulado(ge, 3, "Logradouro", Campo(ge, self.v_logradouro, largura=40))
        campo_rotulado(ge, 6, "Complemento", Campo(ge, self.v_complemento, largura=40))
        campo_rotulado(ge, 9, "Bairro", Campo(ge, self.v_bairro, largura=22), col=0, columnspan=1)
        linha_mun = tk.Frame(ge, bg=P.superficie)
        campo_busca(linha_mun, self.v_end_municipio, do.buscar_municipio, largura=18,
                    ao_escolher=self._ao_escolher_municipio_tomador).pack(side="left")
        Campo(linha_mun, self.v_end_uf, largura=4).pack(side="left", padx=(6, 0))
        campo_rotulado(ge, 9, "Município e UF", linha_mun, col=1, columnspan=1)
        campo_rotulado(ge, 12, "Código IBGE do município", Campo(ge, self.v_end_ibge, largura=12), col=0, columnspan=1,
                       dica="Necessário para a nota (campo cMun). Preenchido sozinho ao escolher o município acima.")

        ui.secao(corpo, "Imóvel (IBS/CBS) — só se este tomador for a operação de um bem imóvel").pack(
            anchor="w", pady=(16, 6))
        cartao_im = Cartao(corpo)
        cartao_im.pack(fill="x")
        gi = cartao_im.corpo
        gi.columnconfigure(0, weight=1)
        gi.columnconfigure(1, weight=1)
        rotulo(gi, "Preenche sozinho a etapa de IBS/CBS quando este tomador casar com uma nota "
                   "(perfil precisa ter \"Operação com bem imóvel\" ligado); município e endereço já "
                   "vêm do endereço acima.", 9, cor="suave", largura=px(480)).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        campo_rotulado(gi, 1, "Inscrição imobiliária/IPTU (opcional)", Campo(gi, self.v_imovel_insc, largura=22), col=0, columnspan=1)
        campo_rotulado(gi, 1, "CIB (8 caracteres, se tiver)", Campo(gi, self.v_imovel_cib, largura=12), col=1, columnspan=1)
        campo_rotulado(gi, 4, "% de copropriedade", Campo(gi, self.v_imovel_cop, largura=10), col=0, columnspan=1,
                       dica="100% se só houver um locador/cedente/arrendador. Abaixo de 100%, o "
                            "\"Valor\" de cada nota/lançamento (manual ou da planilha) deste imóvel é "
                            "tratado como o ALUGUEL TOTAL — a nota declara só a fração deste percentual "
                            "sobre esse total, nunca o valor cheio.")

        ui.secao(corpo, "Descrição para este tomador").pack(anchor="w", pady=(16, 6))
        cartao2 = Cartao(corpo)
        cartao2.pack(fill="x")
        g2 = cartao2.corpo
        for valor, txt in es.TOMADOR_DESCRICAO_MODOS.items():
            ui.radio(g2, txt, valor, self.v_desc_modo, self._atualizar_descricao).pack(anchor="w", pady=1)
        self.caixa_desc = caixa_texto(g2, altura=2, largura=46)
        self.caixa_desc.texto.insert("1.0", t["descricao"]["texto"])
        self.caixa_desc.pack(fill="x", pady=(6, 0))
        marc = tk.Frame(g2, bg=P.superficie)
        marc.pack(anchor="w", pady=(6, 0))
        rotulo(marc, "Inserir:", 9, cor="suave").pack(side="left", padx=(0, 6))
        for m in es.MARCADORES:
            Botao(marc, m, lambda m=m: inserir_marcador(self.caixa_desc.texto, m), estilo="suave", pady=4).pack(side="left", padx=(0, 6))

        ui.secao(corpo, "Informações complementares para este tomador").pack(anchor="w", pady=(16, 6))
        cartao3 = Cartao(corpo)
        cartao3.pack(fill="x")
        g3 = cartao3.corpo
        for valor, txt in es.TOMADOR_INFO_MODOS.items():
            ui.radio(g3, txt, valor, self.v_info_modo, self._atualizar_info).pack(anchor="w", pady=1)
        self.caixa_info = caixa_texto(g3, altura=2, largura=46)
        self.caixa_info.texto.insert("1.0", t["informacoes_complementares"]["texto"])
        self.caixa_info.pack(fill="x", pady=(6, 0))

        self._atualizar_descricao()
        self._atualizar_info()
        self.l_erro = rotulo(self, "", 10, cor="erro", largura=px(500))
        self.l_erro.pack(anchor="w", pady=(8, 0))
        lin = tk.Frame(self, bg=P.fundo)
        lin.pack(fill="x", pady=(8, 0))
        Botao(lin, "Cancelar", self.destroy).pack(side="right")
        Botao(lin, "Salvar tomador", self._salvar, estilo="primario").pack(side="right", padx=(0, 8))

    @staticmethod
    def _num_str(v) -> str:
        if v in (None, ""):
            return ""
        try:
            return f"{float(v):g}".replace(".", ",")
        except (TypeError, ValueError):
            return str(v)

    def _atualizar_descricao(self):
        self.caixa_desc.texto.configure(state="normal" if self.v_desc_modo.get() != "herdar" else "disabled")

    def _atualizar_info(self):
        self.caixa_info.texto.configure(state="normal" if self.v_info_modo.get() != "herdar" else "disabled")

    def _ao_escolher_municipio_tomador(self, escolhido):
        reg = do.municipio_por_texto_formatado(escolhido)
        if reg:
            self.v_end_municipio.set(reg["municipio"])
            self.v_end_uf.set(reg["uf"])
            self.v_end_ibge.set(reg["codigo_ibge"])

    def _salvar(self):
        nome = self.v_nome.get().strip()
        doc = self.v_doc.get().strip()
        nome_para_modo = {v: k for k, v in es.TOMADOR_IDENTIFICACAO_MODOS.items()}
        modo = nome_para_modo.get(self.v_identificacao.get(), "herdar")
        modo_efetivo = modo if modo != "herdar" else self.identificacao_padrao_empresa
        endereco = {"cep": self.v_cep.get().strip(), "logradouro": self.v_logradouro.get().strip(),
                    "numero": self.v_numero.get().strip(), "complemento": self.v_complemento.get().strip(),
                    "bairro": self.v_bairro.get().strip(), "municipio": self.v_end_municipio.get().strip(),
                    "uf": self.v_end_uf.get().strip().upper(), "codigo_municipio_ibge": self.v_end_ibge.get().strip()}
        tem_endereco = bool(endereco["logradouro"] and endereco["municipio"])
        if not nome:
            self.l_erro.config(text="Dê um nome para o tomador.")
            return
        if not doc and not tem_endereco:
            self.l_erro.config(text="Informe o documento ou o endereço completo: é por aí que a nota é reconhecida.")
            return
        if modo_efetivo == "endereco" and not tem_endereco:
            self.l_erro.config(text="Este tomador está configurado para exigir endereço completo: informe pelo menos logradouro e município.")
            return
        try:
            imovel_cop = float((self.v_imovel_cop.get() or "100").replace(",", "."))
        except ValueError:
            imovel_cop = 100.0
        imovel = {"inscricao_imobiliaria": self.v_imovel_insc.get().strip(), "cib": self.v_imovel_cib.get().strip(),
                  "copropriedade": imovel_cop}
        self.tomador.update({
            "nome": nome, "documento": doc, "modo_identificacao": modo, "endereco": endereco, "imovel": imovel,
            "ativo": self.v_ativo.get(),
            "telefone": re.sub(r"\D", "", self.v_telefone.get()), "email": self.v_email.get().strip(),
            "perfil_id": self._id_por_nome.get(self.v_perfil.get()),
            "descricao": {"modo": self.v_desc_modo.get(), "texto": self.caixa_desc.texto.get("1.0", "end-1c")},
            "informacoes_complementares": {"modo": self.v_info_modo.get(), "texto": self.caixa_info.texto.get("1.0", "end-1c")},
        })
        self.resultado = self.tomador
        self.destroy()


class DialogoPreviaImportacaoTomadores(Modal):
    """Prévia antes de gravar: mostra quem vai entrar e os avisos/erros linha a linha, sem tocar
    na configuração até o usuário confirmar."""

    def __init__(self, pai, tomadores: list, erros: list, ao_confirmar):
        super().__init__(pai, "Prévia da importação", largura=560, altura=600)
        self.resizable(True, True)
        self.minsize(px(480), px(420))
        self.tomadores = tomadores
        self.ao_confirmar = ao_confirmar
        self._montar(erros)
        self.bind("<Escape>", lambda *_: self.destroy())
        self.mostrar()

    def _montar(self, erros):
        qtd = len(self.tomadores)
        ui.titulo(self, "Prévia da importação",
                  f"{qtd} tomador(es) pronto(s) pra importar." if qtd else "Nenhum tomador pronto pra importar."
                  ).pack(anchor="w", pady=(0, 12))
        rol = Rolavel(self)
        rol.pack(fill="both", expand=True)
        corpo = rol.corpo
        if erros:
            ui.secao(corpo, f"Avisos ({len(erros)})").pack(anchor="w", pady=(0, 6))
            cartao = Cartao(corpo, pad=12)
            cartao.pack(fill="x", pady=(0, 12))
            for e in erros:
                rotulo(cartao.corpo, f"• {e}", 9, cor="aviso_texto", largura=px(500)).pack(anchor="w", pady=(0, 4))
        if self.tomadores:
            ui.secao(corpo, "Tomadores a importar").pack(anchor="w", pady=(0, 6))
            for t in self.tomadores:
                c = Cartao(corpo, pad=10)
                c.pack(fill="x", pady=(0, 6))
                rotulo(c.corpo, t["nome"], 10, "bold", "verde_escuro").pack(anchor="w")
                ref = t["documento"] or es.endereco_completo(t) or "—"
                rotulo(c.corpo, ref, 9, cor="suave", largura=px(480)).pack(anchor="w")
        lin = tk.Frame(self, bg=P.fundo)
        lin.pack(fill="x", pady=(8, 0))
        Botao(lin, "Cancelar", self.destroy).pack(side="right")
        if self.tomadores:
            Botao(lin, f"Importar {len(self.tomadores)} tomador(es)", self._confirmar, estilo="primario").pack(
                side="right", padx=(0, 8))

    def _confirmar(self):
        self.ao_confirmar(self.tomadores)
        self.destroy()


# ============================================================================= configuração da empresa
class DialogoConfiguracaoEmissao(Modal):
    def __init__(self, pai, store, emp: dict):
        super().__init__(pai, f"Configurar emissão - {emp['nome']}", largura=760, altura=820)
        self.resizable(True, True)
        self.minsize(px(640), px(540))
        self.store, self.emp, self.salvou = store, emp, False
        self.cfg = es.migrar(emp.get("emissao"))
        self.v_aba = tk.StringVar(value="empresa")
        self._montar()
        self.bind("<Escape>", lambda *_: self.destroy())
        self.mostrar()

    def _montar(self):
        ui.titulo(self, f"Configurar emissão — {self.emp['nome']}",
                  "Preenchido uma vez, usado em todas as emissões desta empresa.").pack(anchor="w", pady=(0, 12))
        self.seg = Segmentado(self, [("empresa", "Empresa"), ("perfis", "Perfis de serviço"), ("tomadores", "Tomadores recorrentes")],
                              self.v_aba, self._trocar_aba)
        self.seg.pack(anchor="w", pady=(0, 12))
        self.area = tk.Frame(self, bg=P.fundo)
        self.area.pack(fill="both", expand=True)
        self.f_empresa = self._aba_empresa(self.area)
        self.f_perfis = self._aba_perfis(self.area)
        self.f_tomadores = self._aba_tomadores(self.area)
        self.f_empresa.pack(fill="both", expand=True)

        self.l_erro = rotulo(self, "", 10, cor="erro", largura=px(700))
        self.l_erro.pack(anchor="w", pady=(10, 0))
        lin = tk.Frame(self, bg=P.fundo)
        lin.pack(fill="x", pady=(8, 0))
        Botao(lin, "Cancelar", self.destroy).pack(side="right")
        Botao(lin, "Salvar configuração", self._salvar, estilo="primario").pack(side="right", padx=(0, 8))

    def _trocar_aba(self):
        for f in (self.f_empresa, self.f_perfis, self.f_tomadores):
            f.pack_forget()
        {"empresa": self.f_empresa, "perfis": self.f_perfis, "tomadores": self.f_tomadores}[self.v_aba.get()].pack(fill="both", expand=True)

    # ------------------------------------------------------------------ aba Empresa
    def _aba_empresa(self, pai):
        f = Rolavel(pai)
        corpo = f.corpo
        cfg = self.cfg
        self.v_regime = tk.StringVar(value=es.REGIMES.get(cfg["regime"], es.REGIMES["simples"]))
        self.v_reg_esp = tk.StringVar(
            value=es.REGIME_ESPECIAL_TRIBUTACAO.get(cfg.get("regime_especial_tributacao", 0), es.REGIME_ESPECIAL_TRIBUTACAO[0]))
        self.v_im = tk.StringVar(value=cfg["inscricao_municipal"])
        self.v_telefone = tk.StringVar(value=cfg.get("telefone", ""))
        self.v_email = tk.StringVar(value=cfg.get("email", ""))
        self.v_municipio = tk.StringVar(value=cfg["municipio"])
        self.v_uf = tk.StringVar(value=cfg["uf"])
        self.v_cod_ibge = tk.StringVar(value=cfg["codigo_municipio_ibge"])
        end = cfg["endereco"]
        self.v_end_cep = tk.StringVar(value=end["cep"])
        self.v_end_logradouro = tk.StringVar(value=end["logradouro"])
        self.v_end_numero = tk.StringVar(value=end["numero"])
        self.v_end_complemento = tk.StringVar(value=end["complemento"])
        self.v_end_bairro = tk.StringVar(value=end["bairro"])
        self.v_aliq_simples = tk.StringVar(value=f"{cfg['simples']['aliquota_mes']:.4f}".replace(".", ",") if cfg["simples"]["aliquota_mes"] else "")
        self.v_pct_trib_federal = tk.StringVar(value=f"{cfg.get('percentual_tributos_federais', 11.33):.2f}".replace(".", ","))
        self.v_pct_trib_estadual = tk.StringVar(value=f"{cfg.get('percentual_tributos_estaduais', 0.0):.2f}".replace(".", ","))
        self.v_pct_trib_municipal = tk.StringVar(value=f"{cfg.get('percentual_tributos_municipais', 0.0):.2f}".replace(".", ","))
        self.v_redutor_social = tk.StringVar(value=f"{cfg.get('redutor_social_locacao_valor', 652.52):.2f}".replace(".", ","))
        self.v_identificacao_padrao = tk.StringVar(
            value=es.MODOS_IDENTIFICACAO.get(cfg.get("identificacao_tomador_padrao", "documento"), es.MODOS_IDENTIFICACAO["documento"]))
        self.v_ambiente = tk.StringVar(value=es.AMBIENTES.get(cfg.get("ambiente", "1"), es.AMBIENTES["1"]))

        cartao = Cartao(corpo)
        cartao.pack(fill="x")
        g = cartao.corpo
        g.columnconfigure(0, weight=1)
        g.columnconfigure(1, weight=1)
        rotulo(g, "Regime tributário", 9, "bold", "suave").grid(row=0, column=0, sticky="w", pady=(0, 3))
        rotulo(g, "Regime especial de tributação — opcional", 9, "bold", "suave").grid(row=0, column=1, sticky="w", pady=(0, 3))
        ttk.Combobox(g, textvariable=self.v_regime, values=list(es.REGIMES.values()), state="readonly", width=24, font=F(10)).grid(
            row=1, column=0, sticky="w", pady=(0, 10))
        ttk.Combobox(g, textvariable=self.v_reg_esp, values=list(es.REGIME_ESPECIAL_TRIBUTACAO.values()), state="readonly",
                    width=24, font=F(10)).grid(row=1, column=1, sticky="w", pady=(0, 10))
        campo_rotulado(g, 2, "Inscrição Municipal (IM) — opcional", Campo(g, self.v_im, largura=22), col=0, columnspan=1)
        campo_rotulado(g, 2, "Município e UF do prestador", self._linha_municipio(g), col=1, columnspan=1)
        campo_rotulado(g, 4, "Telefone da empresa — opcional", Campo(g, self.v_telefone, largura=22), col=0, columnspan=1)
        campo_rotulado(g, 4, "E-mail da empresa — opcional", Campo(g, self.v_email, largura=30), col=1, columnspan=1)
        self.f_simples = tk.Frame(g, bg=P.superficie)
        self.f_simples.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        rotulo(self.f_simples, "Alíquota do Simples do mês (%)", 9, "bold", "suave").pack(anchor="w")
        Campo(self.f_simples, self.v_aliq_simples, largura=10).pack(anchor="w", pady=(3, 0))
        rotulo(self.f_simples, "Tirada do PGDAS-D do mês da competência: muda a cada emissão de guia.", 9, cor="suave",
              largura=px(600)).pack(anchor="w", pady=(2, 0))
        self.f_federal_aproximado = tk.Frame(g, bg=P.superficie)
        self.f_federal_aproximado.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        rotulo(self.f_federal_aproximado, "Percentual aproximado dos tributos - Lei 12.741/2012 (%)",
               9, "bold", "suave").pack(anchor="w")
        linha_trib = tk.Frame(self.f_federal_aproximado, bg=P.superficie)
        linha_trib.pack(anchor="w", pady=(3, 0))
        rotulo(linha_trib, "Federal", 9, cor="suave").grid(row=0, column=0, sticky="w")
        rotulo(linha_trib, "Estadual", 9, cor="suave").grid(row=0, column=1, sticky="w", padx=(10, 0))
        rotulo(linha_trib, "Municipal", 9, cor="suave").grid(row=0, column=2, sticky="w", padx=(10, 0))
        Campo(linha_trib, self.v_pct_trib_federal, largura=10).grid(row=1, column=0, sticky="w")
        Campo(linha_trib, self.v_pct_trib_estadual, largura=10).grid(row=1, column=1, sticky="w", padx=(10, 0))
        Campo(linha_trib, self.v_pct_trib_municipal, largura=10).grid(row=1, column=2, sticky="w", padx=(10, 0))
        rotulo(self.f_federal_aproximado,
               "Mostrado na nota como \"valor aproximado dos tributos\" (quem não é optante do Simples nem MEI "
               "é obrigado a informar). Padrão do Federal 11,33% = PIS 0,65% + COFINS 3% + IRPJ 4,80% + CSLL 2,88% "
               "(presunção padrão de serviços no Lucro Presumido) - ajuste se a composição real for outra. "
               "Estadual/Municipal ficam 0% por padrão (não há presunção federal equivalente para eles; "
               "preencha se o seu serviço tiver ICMS/ISS a considerar na composição aproximada). "
               "Este é o padrão da empresa — cada perfil de serviço pode sobrepor estes 3 valores.",
               9, cor="suave", largura=px(600)).pack(anchor="w", pady=(2, 0))
        rotulo(g, "Como identificar o tomador por padrão", 9, "bold", "suave").grid(row=7, column=0, columnspan=2, sticky="w", pady=(16, 3))
        ttk.Combobox(g, textvariable=self.v_identificacao_padrao, values=list(es.MODOS_IDENTIFICACAO.values()),
                    state="readonly", width=56, font=F(10)).grid(row=8, column=0, columnspan=2, sticky="w")
        rotulo(g, "Vale para os tomadores cadastrados como \"usar o padrão da empresa\". Cada tomador pode sobrepor.",
              9, cor="suave", largura=px(600)).grid(row=9, column=0, columnspan=2, sticky="w", pady=(2, 0))
        rotulo(g, "Ambiente de transmissão da NFS-e", 9, "bold", "suave").grid(row=10, column=0, columnspan=2, sticky="w", pady=(16, 3))
        ttk.Combobox(g, textvariable=self.v_ambiente, values=list(es.AMBIENTES.values()), state="readonly",
                    width=56, font=F(10)).grid(row=11, column=0, columnspan=2, sticky="w")
        rotulo(g, "Escolhe junto o host de transmissão e o leiaute da DPS (1.01 ou 1.02). Ambiente 2 é piloto: "
                  "o endpoint /v2/ ainda não tem confirmação oficial do governo — mude só para uma empresa "
                  "já autorizada para o piloto.",
              9, cor="suave", largura=px(600)).grid(row=12, column=0, columnspan=2, sticky="w", pady=(2, 0))
        rotulo(g, "Redutor social de locação vigente (R$/mês/imóvel)", 9, "bold", "suave").grid(
            row=13, column=0, columnspan=2, sticky="w", pady=(16, 3))
        Campo(g, self.v_redutor_social, largura=10).grid(row=14, column=0, sticky="w")
        rotulo(g, "Art. 260, LC 214/2025 (redação da LC 227/2026): base R$ 600,00/mês/imóvel, atualizada "
                  "mensalmente pelo IPCA desde 16/01/2025. Padrão aqui (R$ 652,52): ESTIMATIVA NÃO OFICIAL "
                  "com o IPCA público do IBGE até nov/2026 — falta o índice de dez/2026 e um ato do Comitê "
                  "Gestor do IBS/RFB fixando o valor oficial. Atualize aqui quando tiver um número melhor. "
                  "Usado no ajuste automático \"04\" (redutor social) das notas de locação residencial "
                  "(CTN 99.03, NBS 1.1002.10.00), sempre limitado à base de cálculo líquida da nota.",
              9, cor="suave", largura=px(600)).grid(row=15, column=0, columnspan=2, sticky="w", pady=(2, 0))

        ui.secao(corpo, "Endereço do prestador (obrigatório na nota)").pack(anchor="w", pady=(16, 6))
        cartao_end = Cartao(corpo)
        cartao_end.pack(fill="x")
        ge = cartao_end.corpo
        ge.columnconfigure(0, weight=1)
        ge.columnconfigure(1, weight=1)
        campo_rotulado(ge, 0, "CEP", Campo(ge, self.v_end_cep, largura=12), col=0, columnspan=1)
        campo_rotulado(ge, 0, "Número", Campo(ge, self.v_end_numero, largura=12), col=1, columnspan=1)
        campo_rotulado(ge, 3, "Logradouro", Campo(ge, self.v_end_logradouro, largura=40))
        campo_rotulado(ge, 6, "Complemento", Campo(ge, self.v_end_complemento, largura=40))
        campo_rotulado(ge, 9, "Bairro", Campo(ge, self.v_end_bairro, largura=22), col=0, columnspan=1)
        campo_rotulado(ge, 9, "Código IBGE do município", Campo(ge, self.v_cod_ibge, largura=12), col=1, columnspan=1,
                       dica="Necessário pra nota (campo cMun). Preenchido sozinho ao escolher o município acima.")

        self.v_regime.trace_add("write", lambda *_: self._atualizar_regime())
        self._atualizar_regime()
        return f

    def _linha_municipio(self, g):
        linha = tk.Frame(g, bg=P.superficie)
        campo_busca(linha, self.v_municipio, do.buscar_municipio, largura=22,
                    ao_escolher=self._ao_escolher_municipio_empresa).pack(side="left")
        Campo(linha, self.v_uf, largura=4).pack(side="left", padx=(6, 0))
        return linha

    def _ao_escolher_municipio_empresa(self, escolhido):
        reg = do.municipio_por_texto_formatado(escolhido)
        if reg:
            self.v_municipio.set(reg["municipio"])
            self.v_uf.set(reg["uf"])
            self.v_cod_ibge.set(reg["codigo_ibge"])

    def _atualizar_regime(self):
        chave = {v: k for k, v in es.REGIMES.items()}.get(self.v_regime.get(), "simples")
        if chave == "simples":
            self.f_simples.grid()
            self.f_federal_aproximado.grid_remove()
        elif chave == "mei":
            self.f_simples.grid_remove()
            self.f_federal_aproximado.grid_remove()
        else:  # presumido/real - não optante do Simples: totTrib exige o percentual aproximado
            self.f_simples.grid_remove()
            self.f_federal_aproximado.grid()

    def _regime_chave(self) -> str:
        return {v: k for k, v in es.REGIMES.items()}.get(self.v_regime.get(), "simples")

    # ------------------------------------------------------------------ aba Perfis
    def _aba_perfis(self, pai):
        f = tk.Frame(pai, bg=P.fundo)
        cab = tk.Frame(f, bg=P.fundo)
        cab.pack(fill="x", pady=(0, 10))
        rotulo(cab, "Cada perfil tem seu próprio CTN, NBS, tributação e descrição. Empresas com um único tipo de serviço "
                    "precisam de só um perfil.", 10, cor="suave", largura=px(620)).pack(anchor="w")
        Botao(cab, "+  Novo perfil", self._novo_perfil, estilo="primario").pack(anchor="w", pady=(8, 0))
        self.rol_perfis = Rolavel(f)
        self.rol_perfis.pack(fill="both", expand=True)
        self._lista_perfis()
        return f

    def _lista_perfis(self):
        corpo = self.rol_perfis.corpo
        for w in corpo.winfo_children():
            w.destroy()
        if not self.cfg["perfis"]:
            rotulo(corpo, "Nenhum perfil cadastrado ainda.", 10, cor="suave").pack(anchor="w", pady=(10, 0))
            return
        for p in self.cfg["perfis"]:
            c = Cartao(corpo, pad=12)
            c.pack(fill="x", pady=(0, 8))
            k = c.corpo
            k.columnconfigure(0, weight=1)
            topo = tk.Frame(k, bg=P.superficie)
            topo.grid(row=0, column=0, sticky="ew")
            rotulo(topo, p["nome"] or "(sem nome)", 12, "bold", "verde_escuro").pack(side="left")
            if p["id"] == self.cfg.get("perfil_padrao_id"):
                Chip(topo, "Padrão", "verde").pack(side="left", padx=(8, 0))
            if not p["ativo"]:
                Chip(topo, "Inativo", "neutro").pack(side="left", padx=(8, 0))
            rotulo(k, f"CTN {p['ctn'] or '—'} · NBS {p['nbs'] or '—'}", 9, cor="suave", largura=px(620)).grid(
                row=1, column=0, sticky="w", pady=(2, 8))
            bt = tk.Frame(k, bg=P.superficie)
            bt.grid(row=2, column=0, sticky="w")
            Botao(bt, "Editar", lambda pid=p["id"]: self._editar_perfil(pid), pady=6).pack(side="left")
            Botao(bt, "Duplicar", lambda pid=p["id"]: self._duplicar_perfil(pid), pady=6).pack(side="left", padx=(8, 0))
            if p["id"] != self.cfg.get("perfil_padrao_id"):
                Botao(bt, "Tornar padrão", lambda pid=p["id"]: self._tornar_padrao(pid), pady=6).pack(side="left", padx=(8, 0))
            Botao(bt, "Excluir", lambda pid=p["id"]: self._excluir_perfil(pid), estilo="perigo", pady=6).pack(side="left", padx=(8, 0))

    def _novo_perfil(self):
        novo = es.perfil_padrao()
        d = DialogoPerfilServico(self, novo, self._regime_chave(), outros_perfis=self.cfg["perfis"])
        self.wait_window(d)
        self.grab_set()
        if d.resultado:
            self.cfg["perfis"].append(d.resultado)
            if not self.cfg.get("perfil_padrao_id"):
                self.cfg["perfil_padrao_id"] = d.resultado["id"]
            self._lista_perfis()

    def _editar_perfil(self, perfil_id):
        atual = es.perfil_por_id(self.cfg, perfil_id)
        if not atual:
            return
        d = DialogoPerfilServico(self, dict(atual), self._regime_chave(), outros_perfis=self.cfg["perfis"])
        self.wait_window(d)
        self.grab_set()
        if d.resultado:
            self.cfg["perfis"] = [d.resultado if p["id"] == perfil_id else p for p in self.cfg["perfis"]]
            self._lista_perfis()

    def _duplicar_perfil(self, perfil_id):
        """Copia um perfil existente (novo id, sem ser o padrão) e já abre a cópia pra editar
        só o que muda — evita recriar tudo do zero por uma diferença pequena."""
        atual = es.perfil_por_id(self.cfg, perfil_id)
        if not atual:
            return
        copia = {**atual, "id": es.perfil_padrao()["id"], "nome": f"{atual['nome']} (cópia)"}
        d = DialogoPerfilServico(self, copia, self._regime_chave(), outros_perfis=self.cfg["perfis"])
        self.wait_window(d)
        self.grab_set()
        if d.resultado:
            self.cfg["perfis"].append(d.resultado)
            self._lista_perfis()

    def _tornar_padrao(self, perfil_id):
        self.cfg["perfil_padrao_id"] = perfil_id
        self._lista_perfis()

    def _excluir_perfil(self, perfil_id):
        if len(self.cfg["perfis"]) <= 1:
            ui.avisar(self, "Pelo menos um perfil", "A empresa precisa de ao menos um perfil de serviço.")
            self.grab_set()
            return
        em_uso = [t["nome"] for t in self.cfg["tomadores"] if t.get("perfil_id") == perfil_id]
        if em_uso and not ui.perguntar(
                self, "Perfil em uso por tomadores",
                f"{', '.join(em_uso)} usa(m) este perfil e passará(ão) a usar o perfil padrão da empresa. Excluir mesmo assim?",
                sim="Excluir", nao="Cancelar", perigo=True):
            self.grab_set()
            return
        self.cfg["perfis"] = [p for p in self.cfg["perfis"] if p["id"] != perfil_id]
        for t in self.cfg["tomadores"]:
            if t.get("perfil_id") == perfil_id:
                t["perfil_id"] = None
        if self.cfg.get("perfil_padrao_id") == perfil_id:
            self.cfg["perfil_padrao_id"] = self.cfg["perfis"][0]["id"]
        self._lista_perfis()

    # ------------------------------------------------------------------ aba Tomadores
    def _aba_tomadores(self, pai):
        f = tk.Frame(pai, bg=P.fundo)
        cab = tk.Frame(f, bg=P.fundo)
        cab.pack(fill="x", pady=(0, 10))
        rotulo(cab, "Quando uma nota bater com o documento, nome ou endereço de um tomador cadastrado, o perfil dele "
                    "é usado sem perguntar.", 10, cor="suave", largura=px(620)).pack(anchor="w")
        linha_bt = tk.Frame(cab, bg=P.fundo)
        linha_bt.pack(anchor="w", pady=(8, 0))
        Botao(linha_bt, "+  Novo tomador", self._novo_tomador, estilo="primario").pack(side="left")
        Botao(linha_bt, "Importar planilha", self._importar_tomadores).pack(side="left", padx=(8, 0))
        Botao(linha_bt, "Baixar modelo", self._baixar_modelo_tomadores).pack(side="left", padx=(8, 0))
        self.rol_tomadores = Rolavel(f)
        self.rol_tomadores.pack(fill="both", expand=True)
        self._lista_tomadores()
        return f

    def _lista_tomadores(self):
        corpo = self.rol_tomadores.corpo
        for w in corpo.winfo_children():
            w.destroy()
        if not self.cfg["tomadores"]:
            rotulo(corpo, "Nenhum tomador recorrente cadastrado. Sem isso, a emissão pergunta o perfil nota a nota.",
                  10, cor="suave", largura=px(600)).pack(anchor="w", pady=(10, 0))
            return
        nomes_perfis = {p["id"]: p["nome"] for p in self.cfg["perfis"]}
        duplicados = es.tomadores_com_endereco_duplicado(self.cfg)
        for t in self.cfg["tomadores"]:
            c = Cartao(corpo, pad=12)
            c.pack(fill="x", pady=(0, 8))
            k = c.corpo
            k.columnconfigure(0, weight=1)
            topo = tk.Frame(k, bg=P.superficie)
            topo.grid(row=0, column=0, sticky="ew")
            rotulo(topo, t["nome"] or "(sem nome)", 12, "bold", "verde_escuro").pack(side="left")
            if not t.get("ativo", True):
                Chip(topo, "Inativo", "neutro").pack(side="left", padx=(8, 0))
            if t["id"] in duplicados:
                Chip(topo, "Endereço igual a outro cadastro", "amarelo").pack(side="left", padx=(8, 0))
            perfil_nome = nomes_perfis.get(t.get("perfil_id"), "perfil padrão da empresa")
            identificacao = es.modo_identificacao_efetivo(self.cfg, t)
            referencia = es.endereco_completo(t) if identificacao == "endereco" else t["documento"]
            rotulo(k, f"{referencia or '—'} · perfil: {perfil_nome}", 9, cor="suave", largura=px(620)).grid(
                row=1, column=0, sticky="w", pady=(2, 8))
            bt = tk.Frame(k, bg=P.superficie)
            bt.grid(row=2, column=0, sticky="w")
            Botao(bt, "Editar", lambda tid=t["id"]: self._editar_tomador(tid), pady=6).pack(side="left")
            Botao(bt, "Excluir", lambda tid=t["id"]: self._excluir_tomador(tid), estilo="perigo", pady=6).pack(side="left", padx=(8, 0))

    def _novo_tomador(self):
        d = DialogoTomador(self, es.tomador_padrao(), self.cfg["perfis"], self.cfg.get("identificacao_tomador_padrao", "documento"))
        self.wait_window(d)
        self.grab_set()
        if d.resultado:
            self.cfg["tomadores"].append(d.resultado)
            self._lista_tomadores()

    def _editar_tomador(self, tomador_id):
        atual = next((t for t in self.cfg["tomadores"] if t["id"] == tomador_id), None)
        if not atual:
            return
        d = DialogoTomador(self, dict(atual), self.cfg["perfis"], self.cfg.get("identificacao_tomador_padrao", "documento"))
        self.wait_window(d)
        self.grab_set()
        if d.resultado:
            self.cfg["tomadores"] = [d.resultado if t["id"] == tomador_id else t for t in self.cfg["tomadores"]]
            self._lista_tomadores()

    def _excluir_tomador(self, tomador_id):
        self.cfg["tomadores"] = [t for t in self.cfg["tomadores"] if t["id"] != tomador_id]
        self._lista_tomadores()

    def _baixar_modelo_tomadores(self):
        caminho = filedialog.asksaveasfilename(parent=self, defaultextension=".xlsx",
                                                initialfile="Modelo de tomadores.xlsx",
                                                filetypes=[("Planilha Excel", "*.xlsx")])
        if not caminho:
            return
        tpl.gerar_modelo_xlsx(caminho, perfis=self.cfg["perfis"])
        ui.informar(self, "Modelo salvo", f"Modelo salvo em:\n{caminho}")
        ui.abrir_pasta(Path(caminho).parent)

    def _importar_tomadores(self):
        caminho = filedialog.askopenfilename(parent=self, filetypes=[("Planilha Excel", "*.xlsx")])
        if not caminho:
            return
        try:
            novos, erros = tpl.importar_xlsx(caminho, self.cfg["perfis"],
                                              self.cfg.get("identificacao_tomador_padrao", "documento"))
        except ErroAdge as e:
            ui.erro(self, "Não consegui importar", str(e))
            return
        if not novos and not erros:
            ui.avisar(self, "Nada para importar", "Não encontrei nenhuma linha de dados nessa planilha.")
            return
        DialogoPreviaImportacaoTomadores(self, novos, erros, self._confirmar_importacao_tomadores)

    def _confirmar_importacao_tomadores(self, novos):
        self.cfg["tomadores"].extend(novos)
        self._lista_tomadores()

    # ------------------------------------------------------------------ salvar
    def _salvar(self):
        im, municipio = self.v_im.get().strip(), self.v_municipio.get().strip()
        if not municipio:
            self.l_erro.config(text="Informe o município do prestador.")
            self.v_aba.set("empresa")
            self._trocar_aba()
            return
        try:
            aliq_simples = grafico.parse_brl(self.v_aliq_simples.get()) / 100 if self.v_aliq_simples.get().strip() else 0.0
        except ValueError as e:
            self.l_erro.config(text=str(e))
            self.v_aba.set("empresa")
            self._trocar_aba()
            return
        try:
            pct_trib_federal = grafico.parse_brl(self.v_pct_trib_federal.get()) if self.v_pct_trib_federal.get().strip() else 0.0
            pct_trib_estadual = grafico.parse_brl(self.v_pct_trib_estadual.get()) if self.v_pct_trib_estadual.get().strip() else 0.0
            pct_trib_municipal = grafico.parse_brl(self.v_pct_trib_municipal.get()) if self.v_pct_trib_municipal.get().strip() else 0.0
        except ValueError as e:
            self.l_erro.config(text=str(e))
            self.v_aba.set("empresa")
            self._trocar_aba()
            return
        try:
            for chave, pct_trib in (("percentual_tributos_federais", pct_trib_federal),
                                     ("percentual_tributos_estaduais", pct_trib_estadual),
                                     ("percentual_tributos_municipais", pct_trib_municipal)):
                es.validar_percentual_tributo_aproximado(chave, pct_trib)
        except ValueError as e:
            self.l_erro.config(text=str(e))
            self.v_aba.set("empresa")
            self._trocar_aba()
            return
        try:
            redutor_social = grafico.parse_brl(self.v_redutor_social.get()) if self.v_redutor_social.get().strip() else 0.0
        except ValueError as e:
            self.l_erro.config(text=str(e))
            self.v_aba.set("empresa")
            self._trocar_aba()
            return
        nome_para_identificacao = {v: k for k, v in es.MODOS_IDENTIFICACAO.items()}
        nome_para_reg_esp = {v: k for k, v in es.REGIME_ESPECIAL_TRIBUTACAO.items()}
        nome_para_ambiente = {v: k for k, v in es.AMBIENTES.items()}
        ambiente = nome_para_ambiente.get(self.v_ambiente.get(), "1")
        self.cfg.update({
            "regime": self._regime_chave(), "regime_especial_tributacao": nome_para_reg_esp.get(self.v_reg_esp.get(), 0),
            "inscricao_municipal": im, "municipio": municipio,
            "telefone": re.sub(r"\D", "", self.v_telefone.get()), "email": self.v_email.get().strip(),
            "uf": self.v_uf.get().strip().upper(), "codigo_municipio_ibge": self.v_cod_ibge.get().strip(),
            "endereco": {"cep": self.v_end_cep.get().strip(), "logradouro": self.v_end_logradouro.get().strip(),
                        "numero": self.v_end_numero.get().strip(), "complemento": self.v_end_complemento.get().strip(),
                        "bairro": self.v_end_bairro.get().strip()},
            "simples": {"aliquota_mes": aliq_simples},
            "percentual_tributos_federais": pct_trib_federal,
            "percentual_tributos_estaduais": pct_trib_estadual,
            "percentual_tributos_municipais": pct_trib_municipal,
            "redutor_social_locacao_valor": redutor_social,
            "identificacao_tomador_padrao": nome_para_identificacao.get(self.v_identificacao_padrao.get(), "documento"),
            # ambiente e versao_leiaute sempre trocados juntos (Etapa 5.2) - nunca um sem o outro.
            "ambiente": ambiente, "versao_leiaute": es.versao_leiaute_por_ambiente(ambiente),
        })
        self.cfg = es.migrar(self.cfg)
        real = next((e for e in self.store.empresas if e["id"] == self.emp["id"]), None)
        if real is None:
            self.l_erro.config(text="Esta empresa não existe mais.")
            return
        real["emissao"] = self.cfg
        try:
            self.store.salvar_empresa(real)
        except ErroAdge as e:
            self.l_erro.config(text=str(e))
            return
        self.emp["emissao"] = self.cfg
        self.salvou = True
        self.destroy()
