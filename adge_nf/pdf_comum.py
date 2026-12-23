"""Helpers de PDF (reportlab) compartilhados entre o DANFSe (NFS-e, este módulo) e o
DANFE (NF-e/NFC-e, thread irmã). Aprovação do reportlab pelo Abner em 22/12/2026
("Pode prosseguir com o reportlab"), decidida pela Gestão do projeto — nenhuma outra
biblioteca de PDF foi escolhida por esta thread.

Cobre só o que é comum aos dois documentos auxiliares: canvas A4 em mm, desenho de
texto com fonte/tamanho, blocos com borda e título (NT 008, item 2.2.3, usado "no que
couber" para o layout do DANFE também), e a marca d'água diagonal de documento
cancelado/substituído (NT 008, itens 2.5.1/2.5.2). QR Code fica aqui porque o DANFSe
precisa dele (NT 008, item 2.4.3) via `reportlab.graphics.barcode.qr` — o DANFE usa
código de barras Code-128 (MOC v7.0), que a thread do DANFE mantém no módulo dela.
"""
from __future__ import annotations

import os

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as _canvas

LARGURA_A4_MM = 210.0
ALTURA_A4_MM = 297.0

# NT 008, item 2.4: títulos/rótulos em Arial, conteúdo em Microsoft Sans Serif.
# Fontes reais do Windows (confirmadas em C:\Windows\Fonts\, 22/12/2026); se
# ausentes (ex.: outro SO), cai para Helvetica do próprio reportlab — a diferença
# visual fica registrada aqui, não escondida.
_FONTES_WINDOWS = {
    "Arial": r"C:\Windows\Fonts\arial.ttf",
    "Arial-Bold": r"C:\Windows\Fonts\arialbd.ttf",
    "MSSansSerif": r"C:\Windows\Fonts\micross.ttf",
}

_fontes_registradas = {"ok": False, "usando_fallback": False}


def registrar_fontes() -> dict:
    """Registra Arial/Microsoft Sans Serif no reportlab (NT 008, item 2.4). Chamar
    uma vez por processo. Devolve {"ok": bool, "usando_fallback": bool} — fallback
    True significa que alguma fonte não foi encontrada e Helvetica foi usada no
    lugar (documentar isso ao Abner se acontecer em produção)."""
    if _fontes_registradas["ok"]:
        return dict(_fontes_registradas)
    fallback = False
    for nome, caminho in _FONTES_WINDOWS.items():
        if os.path.isfile(caminho):
            pdfmetrics.registerFont(TTFont(nome, caminho))
        else:
            fallback = True
    _fontes_registradas["ok"] = True
    _fontes_registradas["usando_fallback"] = fallback
    return dict(_fontes_registradas)


def fonte_titulo(negrito: bool = False) -> str:
    """Fonte dos títulos/rótulos (NT 008, item 2.4) — Arial, ou Helvetica se a fonte
    real não estiver disponível no ambiente."""
    estado = registrar_fontes()
    if estado["usando_fallback"] and not os.path.isfile(_FONTES_WINDOWS["Arial"]):
        return "Helvetica-Bold" if negrito else "Helvetica"
    return "Arial-Bold" if negrito else "Arial"


def fonte_conteudo() -> str:
    """Fonte do conteúdo (NT 008, item 2.4) — Microsoft Sans Serif, ou Helvetica se
    ausente."""
    estado = registrar_fontes()
    if estado["usando_fallback"] and not os.path.isfile(_FONTES_WINDOWS["MSSansSerif"]):
        return "Helvetica"
    return "MSSansSerif"


def novo_canvas_a4(destino) -> _canvas.Canvas:
    """Canvas A4 (210x297mm), origem no canto inferior esquerdo, unidades em mm
    (usar `x*mm`/`y*mm` ao posicionar). `destino` é um caminho (str/Path) ou um
    buffer de arquivo (io.BytesIO) — reportlab aceita os dois."""
    registrar_fontes()
    alvo = destino if hasattr(destino, "write") else str(destino)
    return _canvas.Canvas(alvo, pagesize=A4)


def desenhar_texto(c: _canvas.Canvas, x_mm: float, y_mm: float, texto: str, *,
                    fonte: str = None, tamanho: float = 6.0, negrito: bool = False,
                    conteudo: bool = False, cor=None) -> None:
    """Desenha uma linha de texto na posição (x,y) em mm a partir do canto superior
    esquerdo da página (convertido para a origem inferior-esquerda do reportlab).
    `conteudo=True` usa a fonte de conteúdo (Microsoft Sans Serif); por padrão usa a
    fonte de título/rótulo (Arial)."""
    if fonte is None:
        fonte = fonte_conteudo() if conteudo else fonte_titulo(negrito)
    c.setFont(fonte, tamanho)
    if cor is not None:
        c.setFillColor(cor)
    c.drawString(x_mm * mm, (ALTURA_A4_MM - y_mm) * mm, texto or "")


def desenhar_texto_centralizado(c: _canvas.Canvas, x0_mm: float, largura_mm: float, y_mm: float,
                                 texto: str, *, fonte: str = None, tamanho: float = 6.0,
                                 negrito: bool = False, conteudo: bool = False, cor=None) -> None:
    """Como `desenhar_texto`, mas centraliza `texto` dentro de `largura_mm` a partir
    de `x0_mm` (usado nos avisos de ausência — Abner, 23/12/2026, confirmado por
    extração vetorial do PDF oficial real: nota 98, x0 do texto "O DESTINATÁRIO É O
    PRÓPRIO ADQUIRENTE DA OPERAÇÃO" = 68,33mm, centralizado na largura útil do
    documento)."""
    if fonte is None:
        fonte = fonte_conteudo() if conteudo else fonte_titulo(negrito)
    largura_texto_mm = pdfmetrics.stringWidth(texto or "", fonte, tamanho) / mm
    x_mm = x0_mm + (largura_mm - largura_texto_mm) / 2
    desenhar_texto(c, x_mm, y_mm, texto, fonte=fonte, tamanho=tamanho, negrito=negrito, conteudo=conteudo, cor=cor)


def quebrar_texto(c: _canvas.Canvas, texto: str, fonte: str, tamanho: float, largura_mm: float) -> list:
    """Quebra `texto` em linhas que cabem em `largura_mm`, usando a largura real da
    fonte (stringWidth) — evita o texto vazar do quadro (NT 008, item 2.2.3)."""
    texto = (texto or "").strip()
    if not texto:
        return []
    largura_pt = largura_mm * mm
    linhas = []
    for paragrafo in texto.split("\n"):
        palavras = paragrafo.split(" ")
        linha = ""
        for palavra in palavras:
            tentativa = f"{linha} {palavra}".strip()
            if pdfmetrics.stringWidth(tentativa, fonte, tamanho) <= largura_pt or not linha:
                linha = tentativa
            else:
                linhas.append(linha)
                linha = palavra
        if linha:
            linhas.append(linha)
    return linhas


def desenhar_texto_clip(c: _canvas.Canvas, x_mm: float, y_mm: float, texto: str, *,
                         largura_mm: float, fonte: str = None, tamanho: float = 6.0,
                         negrito: bool = False, conteudo: bool = False) -> None:
    """Como `desenhar_texto`, mas corta (com reticências) o texto que não couber em
    `largura_mm`, em vez de deixá-lo vazar por cima do próximo campo."""
    if fonte is None:
        fonte = fonte_conteudo() if conteudo else fonte_titulo(negrito)
    texto = texto or ""
    largura_pt = largura_mm * mm
    if pdfmetrics.stringWidth(texto, fonte, tamanho) > largura_pt:
        while texto and pdfmetrics.stringWidth(texto + "...", fonte, tamanho) > largura_pt:
            texto = texto[:-1]
        texto = (texto + "...") if texto else "..."
    desenhar_texto(c, x_mm, y_mm, texto, fonte=fonte, tamanho=tamanho, negrito=negrito, conteudo=conteudo)


def desenhar_texto_multilinha(c: _canvas.Canvas, x_mm: float, y_mm: float, texto: str, *,
                               largura_mm: float, tamanho: float = 6.0, conteudo: bool = True,
                               negrito: bool = False, entrelinha_mm: float = 3.2,
                               max_linhas: int = None) -> float:
    """Desenha `texto` quebrado em várias linhas dentro de `largura_mm`. Devolve a
    altura (mm) realmente usada. Com `max_linhas`, corta e acrescenta "(...)" na
    última linha (NT 008, item 2.4.5, nota: "Utilizar reticências (...)")."""
    fonte = fonte_conteudo() if conteudo else fonte_titulo(negrito)
    linhas = quebrar_texto(c, texto, fonte, tamanho, largura_mm)
    if max_linhas and len(linhas) > max_linhas:
        linhas = linhas[:max_linhas]
        linhas[-1] = linhas[-1].rstrip() + " (...)"
    for i, linha in enumerate(linhas):
        desenhar_texto(c, x_mm, y_mm + i * entrelinha_mm, linha, fonte=fonte, tamanho=tamanho)
    return len(linhas) * entrelinha_mm


def desenhar_bloco(c: _canvas.Canvas, x_mm: float, y_mm: float, largura_mm: float,
                    altura_mm: float, *, titulo: str = "", espessura_mm: float = 0.2) -> None:
    """Retângulo com borda (NT 008, item 2.2.3) e, se houver, título em caixa alta
    numa faixa superior fina dentro do próprio bloco."""
    c.setLineWidth(espessura_mm * mm)
    y0 = ALTURA_A4_MM - y_mm - altura_mm
    c.rect(x_mm * mm, y0 * mm, largura_mm * mm, altura_mm * mm)
    if titulo:
        desenhar_texto(c, x_mm + 1, y_mm + 3, titulo.upper(), tamanho=5.5, negrito=True)


def desenhar_moldura(c: _canvas.Canvas, x_mm: float, y_mm: float, largura_mm: float,
                      altura_mm: float, *, espessura_mm: float = 0.3) -> None:
    """Uma única moldura retangular (p.ex. ao redor de todo o documento), sem
    título — usada por quem desenha o documento inteiro como um bloco só, com
    separadores internos em linha (ver `desenhar_linha`) em vez de uma caixa por
    bloco."""
    c.setLineWidth(espessura_mm * mm)
    y0 = ALTURA_A4_MM - y_mm - altura_mm
    c.rect(x_mm * mm, y0 * mm, largura_mm * mm, altura_mm * mm)
    _registrar(c, "moldura", x_mm=x_mm, y_mm=y_mm, largura_mm=largura_mm, altura_mm=altura_mm)


def desenhar_linha(c: _canvas.Canvas, x_mm: float, y_mm: float, largura_mm: float, *,
                    espessura_mm: float = 0.2) -> None:
    """Uma linha horizontal simples (separador entre seções de um documento cuja
    moldura externa é única — ver `desenhar_moldura` — em vez de uma caixa com
    borda própria em cada bloco)."""
    c.setLineWidth(espessura_mm * mm)
    yy = (ALTURA_A4_MM - y_mm) * mm
    c.line(x_mm * mm, yy, (x_mm + largura_mm) * mm, yy)
    _registrar(c, "linha", x_mm=x_mm, y_mm=y_mm, largura_mm=largura_mm)


def desenhar_linha_vertical(c: _canvas.Canvas, x_mm: float, y_mm: float, altura_mm: float, *,
                             espessura_mm: float = 0.2) -> None:
    """Uma linha vertical simples (divisória de coluna de uma tabelinha, p.ex. o
    bloco final de assinatura/ciência)."""
    c.setLineWidth(espessura_mm * mm)
    y0 = (ALTURA_A4_MM - y_mm - altura_mm) * mm
    y1 = (ALTURA_A4_MM - y_mm) * mm
    c.line(x_mm * mm, y0, x_mm * mm, y1)
    _registrar(c, "linha_vertical", x_mm=x_mm, y_mm=y_mm, altura_mm=altura_mm)


def desenhar_destaque(c: _canvas.Canvas, x_mm: float, y_mm: float, largura_mm: float,
                       altura_mm: float, *, cor: float = 0.82, origem: str = None) -> None:
    """Retângulo preenchido cinza-claro, sem borda própria — destaque de cor atrás
    do título (ou de um campo específico) de um bloco, só na área do texto, não no
    bloco inteiro. `origem`: identifica, para a Prova de Faca, de qual bloco/regra
    este destaque veio (ex.: o título do bloco, ou o nome da exceção) — opcional,
    não afeta o desenho."""
    y0 = ALTURA_A4_MM - y_mm - altura_mm
    c.saveState()
    c.setFillColorRGB(cor, cor, cor)
    c.rect(x_mm * mm, y0 * mm, largura_mm * mm, altura_mm * mm, fill=1, stroke=0)
    c.restoreState()
    _registrar(c, "destaque", x_mm=x_mm, y_mm=y_mm, largura_mm=largura_mm, altura_mm=altura_mm,
               cor=cor, origem=origem)


# ------------------------------------------------------------------------- Prova de Faca (molde oficial como parte ativa da geração)
# Abner (23/12/2026, "Prova de Faca"): o desenho precisa de um registro próprio —
# não só "o que o olho vê" — para o módulo `danfse_prova_de_faca.py` conferir a
# geometria realmente desenhada contra o molde oficial vendorizado (ver
# `/mnt/project-files/plano_prova_de_faca.md`, aprovado pela Gestão/Analista).
# Mecanismo aditivo: liga-se por canvas (atributo próprio, nunca por mudança de
# assinatura) — a thread do DANFE (NF-e), que nunca chama `iniciar_registro`,
# usa este módulo exatamente como antes, sem qualquer efeito colateral.
def iniciar_registro(c: _canvas.Canvas) -> None:
    """Liga o registro de geometria neste canvas. Chamar antes de desenhar."""
    c._prova_de_faca_registro = []


def registro(c: _canvas.Canvas):
    """A lista de formas registradas neste canvas (linhas, destaques, molduras,
    linhas verticais e transições de bloco), ou None se o registro não foi ligado."""
    return getattr(c, "_prova_de_faca_registro", None)


def registrar_celula(c: _canvas.Canvas, x_mm: float, y_mm: float, largura_mm: float,
                      altura_mm: float, rotulo: str = "") -> None:
    """Anota a caixa (x, y, largura, altura) de um campo — usada pela checagem de
    posição de texto (Acréscimo 2 do Analista Revisor, Prova de Faca): depois de
    gerar o PDF, cada palavra extraída (posição vetorial exata, via pdfplumber) é
    conferida contra a célula mais próxima, para garantir que o texto não vazou
    para a coluna vizinha (NT 008, item 2.2.3; queixa original do Abner)."""
    _registrar(c, "celula", x_mm=x_mm, y_mm=y_mm, largura_mm=largura_mm, altura_mm=altura_mm,
               rotulo=rotulo)


def registrar_transicao_bloco(c: _canvas.Canvas, y_fim_bloco: float, y_proximo_bloco: float, *, origem: str = None) -> None:
    """Anota explicitamente a transição de um bloco para o seguinte — não por
    inferência a partir de posições absolutas, mas no exato ponto em que o código
    decide o "y + altura + respiro". É o registro que a checagem do respiro (nunca
    zero, nunca overlap) usa; pegaria de novo o bug do header→Fornecedor (respiro
    zero) se ele voltasse. `origem`: identifica transições com respiro próprio,
    documentado como exceção no molde oficial (ex.: avisos de ausência
    consecutivos, que no PDF oficial real não têm respiro extra entre si)."""
    _registrar(c, "transicao_bloco", y_fim=y_fim_bloco, y_proximo=y_proximo_bloco,
               respiro_mm=y_proximo_bloco - y_fim_bloco, origem=origem)


def _registrar(c: _canvas.Canvas, tipo: str, **dados) -> None:
    reg = getattr(c, "_prova_de_faca_registro", None)
    if reg is not None:
        reg.append({"tipo": tipo, **dados})


def desenhar_imagem(c: _canvas.Canvas, caminho_imagem, x_mm: float, y_mm: float,
                     largura_mm: float, altura_mm: float) -> None:
    """Desenha uma imagem (ex.: a logomarca da NFS-e, NT 008 item 2.4.3) na caixa
    dada, preservando a proporção original (ajusta dentro do espaço, sem distorcer)."""
    if not os.path.isfile(str(caminho_imagem)):
        return
    y0 = ALTURA_A4_MM - y_mm - altura_mm
    c.drawImage(str(caminho_imagem), x_mm * mm, y0 * mm, width=largura_mm * mm,
                height=altura_mm * mm, preserveAspectRatio=True, anchor="w", mask="auto")


def desenhar_qrcode(c: _canvas.Canvas, x_mm: float, y_mm: float, valor: str, *,
                     tamanho_mm: float = 15.2, nivel_correcao: str = "M") -> None:
    """QR Code (NT 008, item 2.4.3): mínimo 1.52cm x 1.52cm, posição X=17.48cm
    Y=1.67cm no DANFSe Padrão (item 2.4.5) — o chamador passa a posição exata. Usa
    `reportlab.graphics.barcode.qr.QrCodeWidget`, embutido no próprio reportlab
    (sem dependência externa — confirmado via inspeção do pacote instalado)."""
    desenho = Drawing(tamanho_mm * mm, tamanho_mm * mm)
    widget = qr.QrCodeWidget(valor or "")
    widget.barLevel = nivel_correcao
    widget.barWidth = tamanho_mm * mm
    widget.barHeight = tamanho_mm * mm
    desenho.add(widget)
    y0 = ALTURA_A4_MM - y_mm - tamanho_mm
    renderPDF.draw(desenho, c, x_mm * mm, y0 * mm)


def desenhar_marca_dagua(c: _canvas.Canvas, texto: str, *, cor_cinza: float = 0.75,
                          tamanho: float = 60.0, rotacao: float = 45.0) -> None:
    """Marca d'água diagonal para NFS-e cancelada/substituída (NT 008, itens
    2.5.1/2.5.2). O DANFE (NT-e) usa a mesma ideia para seus próprios textos de
    cancelamento/denegação — por isso o helper fica aqui, genérico."""
    c.saveState()
    c.translate((LARGURA_A4_MM / 2) * mm, (ALTURA_A4_MM / 2) * mm)
    c.rotate(rotacao)
    c.setFont(fonte_titulo(negrito=True), tamanho)
    c.setFillGray(cor_cinza)
    c.drawCentredString(0, 0, texto)
    c.restoreState()
