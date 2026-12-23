"""Renderização do PDF do DANFSe (Padrão e Especial), a partir dos campos extraídos
por `adge_nf.danfse.extrair_campos_danfse` (NT 008 - SE/CGNFSe - DANFSe, v1.03.01).

Layout: a ordem dos blocos segue os itens 2.4.5 (Padrão) e 3.4.1 (Especial) da NT
008. Dentro de cada bloco, os campos são dispostos em uma grade de colunas que NÃO
replica pixel a pixel as coordenadas (x/y) dos Anexos I/II — isso exigiria medir a
ilustração da NT 008 com precisão, o que não foi feito — mas segue a mesma ordem,
rótulos e conteúdo mínimo da NT 008, com quebra/corte real de texto (NT 008, item
2.2.3: nada deve vazar do quadro), igual ao "molde visual" do DANFSe emitido pelo
portal nacional (conferido campo a campo contra a NFS-e 98, 22-23/12/2026).
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from . import danfse_prova_de_faca, pdf_comum
from .danfse import blocos_suprimidos

MARGEM = 3.0  # mm (NT 008, item 2.4.5: "CABEÇALHO ... 0,30" cm)
LARGURA_UTIL = pdf_comum.LARGURA_A4_MM - 2 * MARGEM

_LOGO = Path(__file__).resolve().parent / "recursos" / "logo-nfse-horizontal.png"


def _upper_preservando_nfse(texto: str) -> str:
    """Igual a `texto.upper()`, exceto que "NFS-e" nunca vira "NFS-E" — Abner/
    coordenador/analista (achado na v5: todos os títulos e rótulos em caixa alta
    estavam com "NFS-E", mas o PDF oficial real da nota 98 sempre escreve
    "NFS-e", mesmo dentro de um rótulo totalmente maiúsculo — confirmado por
    extração vetorial, ex.: "NÚMERODANFS-e", "EMITENTEDANFS-e")."""
    return re.sub(r"NFS-E", "NFS-e", texto.upper())

_TAMANHO_ROTULO = 6.0   # NT 008, item 2.4.2: títulos/rótulos dos campos, 6pt
_TAMANHO_CONTEUDO = 7.0  # NT 008, item 2.4.4: conteúdo dos campos, 7pt

# Abner (23/12/2026, Prova de Faca — posição absoluta contra a grade oficial v3
# da nota 98): a altura de linha dos blocos do corpo (Fornecedor, Tributação
# Federal, Tributação IBS/CBS, Imóveis, Valor Total etc.) é de ~6,70mm, não
# 6,0mm como assumido antes — confirmado por extração vetorial do PDF oficial
# real (passos de 6,70-6,71mm entre linhas de campo consecutivas, em vários
# blocos diferentes). Não altera a altura das linhas de identificação do
# cabeçalho (que usa seu próprio passo medido, ~7,05mm, já fixo em `_cabecalho`).
_ALTURA_LINHA = 6.7


# ------------------------------------------------------------------------- formatação (NT 008, item 2.4.5/3.4.1)
def _doc(valor: str) -> str:
    """CNPJ "nn.nnn.nnn/nnnn-nn" ou CPF "nnn.nnn.nnn-nn" (NT 008, item 2.4.5, campo
    "CPF/CNPJ/NIF"). NIF ou outro valor não numérico de 11/14 dígitos é devolvido cru."""
    d = re.sub(r"\D", "", valor or "")
    if len(d) == 14:
        return f"{d[0:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:14]}"
    if len(d) == 11:
        return f"{d[0:3]}.{d[3:6]}.{d[6:9]}-{d[9:11]}"
    return valor or ""


def _data(valor: str, *, com_hora: bool = False) -> str:
    """ISO "AAAA-MM-DD[THH:MM:SS...]" -> "DD/MM/AAAA" ou "DD/MM/AAAA HH:MM:SS" (NT
    008, item 2.4: datas no formato brasileiro)."""
    if not valor:
        return ""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}):(\d{2}))?", valor)
    if not m:
        return valor
    data = f"{m[3]}/{m[2]}/{m[1]}"
    if com_hora and m[4]:
        return f"{data} {m[4]}:{m[5]}:{m[6]}"
    return data


def _ctn(valor: str) -> str:
    """Código de Tributação Nacional com máscara "nn.nn.nn" (NT 008, item 3.4.1) —
    o XML grava sem pontos (confirmado na NFS-e 98 real: "990301")."""
    d = re.sub(r"\D", "", valor or "")
    if len(d) == 6:
        return f"{d[0:2]}.{d[2:4]}.{d[4:6]}"
    return valor or ""


def _rs(valor: str) -> str:
    try:
        return "R$ " + f"{float(str(valor).replace(',', '.')):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return ""


def _pct(valor: str) -> str:
    """Percentual com vírgula brasileira e espaço antes do "%" (ex.: "0,10 %")."""
    if not valor:
        return ""
    try:
        return f"{float(str(valor).replace(',', '.')):.2f}".replace(".", ",") + " %"
    except ValueError:
        return f"{valor} %"


def _nbs(valor: str) -> str:
    """Código da NBS com máscara "n.nnnn.nn.nn" (NT 008, item 2.4.5/3.4.1, coluna
    "Tam."), 9 dígitos."""
    d = re.sub(r"\D", "", valor or "")
    if len(d) == 9:
        return f"{d[0]}.{d[1:5]}.{d[5:7]}.{d[7:9]}"
    return valor or ""


def _tel(valor: str) -> str:
    """Telefone com máscara "(DD) NNNNN-NNNN" (celular, 11 dígitos) ou "(DD) NNNN-NNNN"
    (fixo, 10 dígitos) — formato comum de exibição; a NT 008 só define o tamanho do
    campo (20 caracteres), não uma máscara específica."""
    d = re.sub(r"\D", "", valor or "")
    if len(d) == 11:
        return f"({d[0:2]}) {d[2:7]}-{d[7:11]}"
    if len(d) == 10:
        return f"({d[0:2]}) {d[2:6]}-{d[6:10]}"
    return valor or ""


# Abner/coordenador (achado na v5: rodapé "DATA CIENTIFICAÇÃO"/"IDENTIFICAÇÃO E
# ASSINATURA" com "-" embaixo, oficial real não tem): sentinela para um campo
# que deve ficar em branco mesmo tendo rótulo — não é "campo vazio" no sentido
# da NT 008 (Nota 14/12), é um espaço em branco reservado para ciência manual.
SEM_TRACO = object()


# ------------------------------------------------------------------------- grade de campos (sem vazamento: NT 008, item 2.2.3)
def _campo(c, x, y, largura, rotulo, valor, *, altura=_ALTURA_LINHA, deslocamento_valor: float = 5.75) -> None:
    """Um campo "rótulo em cima, conteúdo embaixo" (mesmo padrão visual do bloco de
    identificação, NT 008, item 2.1.2), com rótulo em Título (6pt negrito, item
    2.4.2) e conteúdo em 7pt normal (item 2.4.4), cortado se não couber na largura
    da própria célula — nunca vaza para a célula vizinha (queixa do Abner)."""
    pdf_comum.registrar_celula(c, x, y, largura, altura, rotulo)
    pdf_comum.desenhar_texto(c, x, y + 3.0, rotulo, tamanho=_TAMANHO_ROTULO, negrito=True)
    # NT 008, Nota 14 (2.4.5)/Nota 12 (3.4.1): campo vazio mostra "-". Não se aplica a
    # uma célula sem rótulo (sub-linha "sem label" de descrição, NT 008) que não
    # corresponde a campo algum — aí o vazio fica mesmo em branco.
    if valor is SEM_TRACO:
        texto = ""
    elif valor not in (None, ""):
        texto = str(valor).strip()
    else:
        texto = "-" if rotulo else ""
    # Abner/coordenador (23/12/2026, achado grave na comparação grade×grade): o
    # deslocamento do valor era relativo a `altura` (y + altura - 0,3) — quando
    # `_ALTURA_LINHA` subiu de 6,0 para 6,7mm nesta rodada, TODO valor do
    # documento desceu junto, invadindo visualmente a linha do bloco seguinte
    # (conferido com zoom nos PNGs gerados: "Não Optante", um logradouro longo,
    # valores de Tributação Federal/IBS-CBS, chave do rodapé — todos cortados).
    # Medido por extração vetorial do PDF oficial real (nota 98,
    # grade_oficial_medicoes.json): o respiro rótulo->valor é de ~2,44mm medido
    # a partir do TOPO da própria linha (não do fundo da célula), e é constante
    # em TODAS as linhas do documento, independente da altura da linha (a altura
    # maior só deixa mais espaço em branco ANTES do próximo rótulo, não empurra
    # o valor para baixo). Por isso o deslocamento agora é fixo (não depende de
    # `altura`), calibrado por medição direta no PDF gerado pelo app.
    pdf_comum.desenhar_texto_clip(c, x, y + deslocamento_valor, texto, largura_mm=largura - 2,
                                   tamanho=_TAMANHO_CONTEUDO, conteudo=True)


def _linha_grade(c, y, celulas, *, altura=_ALTURA_LINHA, deslocamento_valor: float = 5.75,
                  x_inicio: float = MARGEM + 2) -> float:
    """`celulas`: lista de (rótulo, valor, largura_mm); desenha lado a lado a partir
    de `x_inicio` (por padrão a margem esquerda + o padding interno de 2mm que não
    cola na moldura externa única do documento) e devolve o y da próxima linha.
    `x_inicio` existe para blocos com borda/caixa própria recuada da moldura (ex.:
    rodapé) — nesse caso o padding interno soma-se ao recuo da própria caixa."""
    x = x_inicio
    for rotulo, valor, largura in celulas:
        _campo(c, x, y, largura, rotulo, valor, altura=altura, deslocamento_valor=deslocamento_valor)
        x += largura
    return y + altura


def _linha_texto_longo(c, y, rotulo, valor, *, largura=LARGURA_UTIL - 4, max_linhas=4) -> float:
    """Campo de texto longo (descrição do serviço, informações complementares etc.),
    com quebra em várias linhas dentro da largura do bloco (NT 008, Nota: "utilizar
    reticências" quando não couber)."""
    if rotulo:
        pdf_comum.desenhar_texto(c, MARGEM + 2, y + 3.0, rotulo, tamanho=_TAMANHO_ROTULO, negrito=True)
    # Abner/coordenador (achado grave na comparação grade×grade): o "2,47mm"
    # medido no PDF oficial é a distância entre os TOPOS DOS GLIFOS renderizados
    # do rótulo e do texto — não a distância a partir de `y` (posição lógica da
    # linha). Como o rótulo é desenhado numa baseline em y+3,0 (não em y+0), usar
    # 2,47 direto aqui colocava o texto ACIMA da própria base do rótulo,
    # sobrepondo as duas linhas (pdfplumber chegou a fundir os caracteres dos
    # dois textos numa única "palavra" ilegível). Mesmo deslocamento calibrado
    # de `_campo()` (5,75mm), que usa a mesma combinação de fontes (rótulo 6pt
    # negrito + conteúdo 7pt) e já foi medido para dar exatamente 2,47mm de
    # respiro entre os glifos renderizados.
    y0_texto = y + (5.75 if rotulo else 3.0)
    texto = (valor or "-").strip() or "-"
    altura = pdf_comum.desenhar_texto_multilinha(c, MARGEM + 2, y0_texto, texto, largura_mm=largura,
                                                   tamanho=_TAMANHO_CONTEUDO, entrelinha_mm=2.8,
                                                   max_linhas=max_linhas)
    altura_final = max(altura, 2.8)
    # Prova de Faca: este é um campo MALEÁVEL (sozinho horizontalmente, pode
    # crescer em altura) — mas a largura da célula continua fixa e registrada,
    # para a checagem de posição de texto poder conferir que o texto não vaza
    # dela mesmo crescendo em altura.
    pdf_comum.registrar_celula(c, MARGEM + 2, y, largura, (y0_texto - y) + altura_final, rotulo or "(texto livre)")
    return y0_texto + altura_final


# ------------------------------------------------------------------------- moldura única do documento (sem caixa por bloco)
# Abner (23/12/2026, imagem anexa): o layout correto tem UMA moldura externa ao
# redor de todo o documento (logo incluso), não uma borda por bloco; cada bloco
# produz só uma linha na base, com padding interno para o texto não colar na
# moldura. Os títulos destes blocos têm destaque de cor (fundo cinza-claro, só na
# área do título, não o bloco inteiro) — lista literal do que o Abner pediu.
_COR_DESTAQUE = 0.949  # RGB(0.949,0.949,0.949) exato, medido por extração vetorial (pdfplumber) do PDF oficial real da nota 98, 23/12/2026

# Abner (23/12/2026, revisão sobre app_grade_v4_especial.png — "a moldura/rodapé
# precisam ficar colados na base da página A4, não logo após o conteúdo"):
# posição Y do topo da linha do rodapé (Data Cientificação/Identificação e
# Assinatura), medida por extração vetorial do PDF oficial real (nota 98,
# Especial): top_mm=280,74. Para o Padrão, nenhum PDF oficial foi medido para
# este valor — "não confirmado em fonte oficial" — usado aqui como melhor
# aproximação por ambos os modelos compartilharem o mesmo layout de página A4.
_Y_RODAPE_FIXO_MM = 280.74

# Abner/coordenador (achado na v5: "a moldura fecha embaixo nessa posição?"):
# posição Y onde a moldura externa única fecha embaixo, medida por extração
# vetorial direta do PDF oficial real (nota 98, página 1, pg.rects — o único
# retângulo com stroke=True e fill=False, de top=1,76mm a bottom=295,27mm).
# Antes, a moldura fechava em `y` (fim do conteúdo do rodapé, 287,82mm),
# deixando a margem inferior da página bem menor que a do oficial.
_Y_MOLDURA_FECHA_MM = 295.27

_TITULOS_DESTAQUE = {
    "Fornecedor", "Prestador / Fornecedor",
    "Adquirente", "Tomador / Adquirente",
    "Operação / Fornecimento", "Serviço Prestado",
    "Imóveis Objeto da Operação",
    "Tributação Federal (Exceto CBS)",
    "Tributação IBS / CBS",
    "Valor Total da NFS-e",
}

_PADDING_LINHA_MM = 2.0  # Abner (23/12/2026): linhas de separação não podem encostar na moldura externa


def _linha_fim_bloco(c, y) -> None:
    """Linha divisória ao final de um bloco — mecanismo único, usado por TODO bloco
    do corpo e também pelo cabeçalho, com recuo lateral de 2mm (medido por pixel no
    DANFSe oficial) para não encostar na moldura externa única do documento.

    Abner/coordenador/analista (achado na v8: fundo cinza do título do bloco
    seguinte cobrindo esta linha, nos casos de respiro bem pequeno entre
    blocos — 0,36mm ou 0mm, ambos medidos no PDF oficial real): o desenho em
    si NÃO muda de posição, só a ORDEM — em vez de desenhar na hora, esta
    função enfileira a linha em `c._linhas_divisorias_pendentes` (criada no
    início de `gerar_pdf_danfse`) e todas as linhas são desenhadas numa
    segunda passada, depois de TODOS os fundos/preenchimentos do corpo, para
    ficarem sempre por cima."""
    c._linhas_divisorias_pendentes.append((MARGEM + _PADDING_LINHA_MM, y, LARGURA_UTIL - 2 * _PADDING_LINHA_MM))


def _marcar_transicao(c, y_fim_bloco, respiro_mm: float = 0.36, *, origem: str = None) -> float:
    """Prova de Faca (23/12/2026, plano aprovado pela Gestão/Analista): registra
    explicitamente a transição de um bloco para o seguinte, em vez de deixar a
    checagem reconstruir por inferência a partir de posições absolutas.

    `respiro_mm` (padrão 0,36mm): o respiro "genérico" de 1mm usado antes era uma
    suposição nunca medida. Abner/Prova de Faca (23/12/2026, checagem de posição
    absoluta contra a nota 98): o respiro real entre blocos de dados consecutivos
    (rótulo-a-rótulo, já contando a própria linha de 6,7mm) é de ~0,36mm — medido
    tanto entre Fornecedor e Adquirente (71,97mm - 71,61mm) quanto entre Imóveis e
    Tributação Federal (139,35mm - 138,99mm), por extração vetorial do PDF oficial
    real. O respiro de Adquirente para o aviso de ausência (Destinatário) é ~0mm
    (92,08mm - 92,07mm), passado explicitamente pelo chamador. 🟡 Para blocos sem
    nota oficial medida, 0,36mm é a melhor evidência disponível, não garantia de
    generalização; mantido como mínimo de segurança (nunca 0mm, nunca overlap)."""
    y_proximo = y_fim_bloco + respiro_mm
    pdf_comum.registrar_transicao_bloco(c, y_fim_bloco, y_proximo, origem=origem)
    return y_proximo


def _col(n: int) -> float:
    """Largura (mm) de `n` das 3 colunas padrão do corpo do DANFSe."""
    return (LARGURA_UTIL / 3.0) * n


def _col4(n: int) -> float:
    """Largura (mm) de `n` das 4 colunas (linhas com 4 campos iguais, 51mm cada —
    confirmado por extração vetorial do PDF oficial real, 23/12/2026)."""
    return (LARGURA_UTIL / 4.0) * n


def _bloco(c, y, altura, titulo="", *, destaque=None, altura_titulo=4.2, desenhar_linha_fim: bool = True) -> float:
    """Título do bloco (com destaque de cor opcional) + uma linha divisória na
    base — não mais uma caixa com 4 lados (ver docstring acima). `destaque=None`
    decide pela lista `_TITULOS_DESTAQUE`; passe True/False para forçar.
    `altura_titulo`: altura do retângulo de destaque — 4,2mm (padrão) quando o
    título ocupa uma linha própria (Fornecedor/Adquirente); passe a altura da
    linha de grade (normalmente 6,0) quando o título fica embutido na coluna 1
    da 1ª linha de dados do bloco (confirmado contra o DANFSe oficial: Tributação
    Federal, Tributação IBS/CBS, Operação/Fornecimento, Imóveis, Valor Total).
    Abner (23/12/2026, "grade global"): o destaque cinza do título cobre só a
    LARGURA da coluna 1 (51mm) — não mais a linha inteira — confirmado por
    extração vetorial do PDF oficial real (pg.rects da nota 98). As únicas 2
    exceções a essa regra (linha Emitente/Situação/Finalidade do cabeçalho, e a
    célula "Valor Líquido da NFS-e + IBS/CBS" na coluna 4) são destaques próprios,
    desenhados fora desta função."""
    if destaque is None:
        destaque = titulo in _TITULOS_DESTAQUE
    if destaque:
        # Abner/coordenador/analista (v8, exceção deliberada — PDF oficial real
        # mede o fundo cinza flush com a coluna, sem recuo lateral): a pedido
        # explícito do Abner, o fundo cinza aqui recua 2mm de cada lado (mesmo
        # recuo que o texto já tinha) para não ficar maior que o texto que ele
        # destaca. Largura = coluna 1 menos 2×2mm. Sem recuo no topo (fica
        # junto da linha divisória de cima, que agora é desenhada por cima —
        # ver fila `_linhas_divisorias_pendentes`).
        pdf_comum.desenhar_destaque(c, MARGEM + 2, y, _col4(1) - 4, altura_titulo, cor=_COR_DESTAQUE, origem=titulo)
    if titulo:
        # Abner (23/12/2026, revisão sobre app_grade_v4_especial.png): título do
        # bloco pequeno demais — tamanho igual ao rótulo "EMITENTE DA NFS-e" do
        # bloco de identificação (7pt, NT 008 item 2.4.2), não 5,5pt.
        # Abner/Analista (achado na comparação grade×grade): registrado como
        # célula própria — sem isso, um título desenhado em linha própria (ex.:
        # "Informações Complementares", que não compartilha linha com dado
        # algum) não tinha nenhuma célula correspondente, e a checagem de
        # vazamento vertical do raster acabava comparando o título contra a
        # célula de dados do bloco ANTERIOR (falso positivo).
        # Abner/Analista: altura registrada menor que `altura_titulo` (que é o
        # espaço visual reservado para o título, não o tamanho real do texto) —
        # evita que a banda da célula do título avance sobre a primeira linha do
        # conteúdo logo abaixo (ex.: "Informações Complementares", onde o texto
        # começa só 5mm depois do início do bloco).
        pdf_comum.registrar_celula(c, MARGEM + 2, y, _col4(1) - 2, min(altura_titulo, 3.6), titulo)
        pdf_comum.desenhar_texto(c, MARGEM + 2, y + 3.0, _upper_preservando_nfse(titulo), tamanho=7.0, negrito=True)
    if desenhar_linha_fim:
        _linha_fim_bloco(c, y + altura)
    return y


def _campo_identificacao(c, x, y, largura, rotulo, valor) -> None:
    """Um campo do bloco "Dados de Identificação da NFS-e" (NT 008, item 2.1.2):
    título em caixa alta, negrito, 7pt (item 2.4.2) e, abaixo, o conteúdo em 7pt
    normal (item 2.4.3).

    Abner/coordenador (achado na v5: "98" bem abaixo de "NÚMERO DA NFS-e", e
    "Fornecedor/NFS-e Gerada/NFS-e regular" cortada pela linha de fim do
    cabeçalho): os deslocamentos antigos (rótulo em y+3, valor em y+7) nunca
    foram medidos contra o PDF oficial — mesmo bug do _campo(), só que aqui com
    rótulo em 7pt negrito (não 6pt). Medido por extração vetorial do PDF
    oficial real (nota 98): o rótulo renderiza com o topo do glifo
    praticamente EM CIMA do início lógico da linha (y), e o valor 2,82mm
    abaixo do rótulo (ex.: "EMITENTE DA NFS-e" em top_mm=37,39 contra y=37,4;
    "Fornecedor" em top_mm=40,22). Medindo o PDF do app antes da correção, o
    "ascent" da fonte 7pt (negrito e normal, mesma ordem de grandeza) é de
    ~1,95mm — por isso o deslocamento do rótulo cai para y+1,95 (renderiza em
    y+0) e o do valor para y+4,77 (renderiza em y+2,82, igual ao oficial)."""
    x = x + 2  # padding interno (o texto não cola na moldura externa única do documento)
    pdf_comum.registrar_celula(c, x, y, largura, 10.0, rotulo)
    pdf_comum.desenhar_texto(c, x, y + 1.95, _upper_preservando_nfse(rotulo), tamanho=7, negrito=True)
    valor_clip = str(valor or "") or "-"
    pdf_comum.desenhar_texto_clip(c, x, y + 4.77, valor_clip, largura_mm=largura - 3,
                                   tamanho=7, conteudo=True)


def _cabecalho(c, campos) -> float:
    """NT 008, item 2.4.3 (Padrão) / item 3.4 (Especial) — coordenadas exatas (cm,
    convertidas para mm) da tabela do item 2.4.5/3.4.1."""
    # CABEÇALHO: 1,16 x 20,40 cm, a partir de (0,30 ; 0,30) — uma única moldura
    # externa cobre o documento inteiro (desenhada por `gerar_pdf_danfse`); aqui só
    # a linha divisória da base do cabeçalho.
    # Abner (23/12/2026, "grade global"): as 3 sub-áreas do topo (logo, título,
    # aviso) têm a MESMA cor de fundo cinza, formando uma única faixa contínua —
    # confirmado por extração vetorial do PDF oficial real (3 pg.rects, mesmo
    # non_stroking_color, nota 98).
    # Abner/coordenador/Gestão/Analista (23/12/2026, v9): recuo lateral
    # deliberado de 2mm de cada lado (mesmo recuo_lateral_cinza_deliberado_mm
    # usado nos títulos de bloco) — antes a faixa cobria a largura toda (204mm)
    # flush nas duas bordas da moldura.
    pdf_comum.desenhar_destaque(c, MARGEM + 2, 3.0, LARGURA_UTIL - 4, 11.6, cor=_COR_DESTAQUE, origem="_faixa_topo")
    _linha_fim_bloco(c, 14.6)
    # Prova de Faca: coluna direita do cabeçalho (município/ambiente/aviso/QR e
    # seu complemento) é uma única célula larga registrada, para a checagem de
    # posição de texto não comparar essas palavras contra a célula vizinha
    # errada (ex.: "Finalidade", na mesma altura) por falta de célula própria.
    pdf_comum.registrar_celula(c, 156.2, 3.0, 50.8, 41.6, "cabeçalho (coluna direita)")
    pdf_comum.registrar_celula(c, 54.1, 3.0, 101.9, 11.6, "cabeçalho (título, centralizado)")
    # LOGOMARCA DA NFS-e: 0,85 x 4,00 cm, a partir de (0,49 ; 0,44)
    pdf_comum.desenhar_imagem(c, _LOGO, 4.9, 4.4, 40.0, 8.5)
    # QUADRO DA DESCRIÇÃO "DANFSe...": 1,16 x 10,19 cm, a partir de (5,41 ; 0,30), centralizado
    titulo = "DANFSe – v2.1" if campos["modelo"] == "padrao" else "DANFSe Especial – v1.0"
    c.setFont(pdf_comum.fonte_titulo(negrito=True), 9)
    from reportlab.lib.units import mm as _mm
    cx = (54.1 + 101.9 / 2) * _mm
    c.drawCentredString(cx, (pdf_comum.ALTURA_A4_MM - 7.0) * _mm, titulo)
    c.drawCentredString(cx, (pdf_comum.ALTURA_A4_MM - 11.0) * _mm, "Documento Auxiliar da NFS-e")
    if campos.get("tipo_ambiente") == "2":
        c.setFillColorRGB(1, 0, 0)
        c.drawCentredString(cx, (pdf_comum.ALTURA_A4_MM - 14.5) * _mm, "NFS-e SEM VALIDADE JURÍDICA")
        c.setFillColorRGB(0, 0, 0)
    # canto direito (15,62 a 20,71 cm de largura): conteúdo difere entre Padrão e Especial
    if campos["modelo"] == "padrao":
        # MUNICÍPIO (xLocEmi+UF): 0,64x5,09cm @ (15,62;0,30); "Não exibir quando cTribNac=99.xx"
        municipio = campos.get("municipio_emitente_sigla_uf") or ""
        if municipio:
            pdf_comum.desenhar_texto(c, 156.2, 6.0, f"Município: {municipio}", tamanho=8, conteudo=True)
        # AMBIENTE GERADOR: 0,24x5,09cm @ (15,62;0,97)
        pdf_comum.desenhar_texto(c, 156.2, 11.8, campos.get("ambiente_gerador") or "-", tamanho=6, conteudo=True)
        # TIPO DE AMBIENTE: 0,24x5,09cm @ (15,62;1,22)
        pdf_comum.desenhar_texto(c, 156.2, 14.4, campos.get("tipo_ambiente") or "-", tamanho=6, conteudo=True)
    else:
        # QUADRO "OPERAÇÃO NÃO SUJEITA...": 0,57x5,09cm @ (15,62;0,30) — NT 008, item 3.4
        pdf_comum.desenhar_texto(c, 156.2, 6.5, "Operação Não Sujeita ao ISSQN", tamanho=8, conteudo=True)
        # TIPO DE AMBIENTE: 0,57x5,09cm @ (15,62;0,90)
        pdf_comum.desenhar_texto(c, 156.2, 12.5, f"Tipo de Ambiente: {campos.get('tipo_ambiente') or '-'}", tamanho=6, conteudo=True)

    # QUADRO DO QR CODE: 1,52 x 1,52 cm @ (17,48 ; 1,67) — NT 008, item 2.4.5/3.4.1
    pdf_comum.desenhar_qrcode(c, 174.8, 16.7, campos["url_qrcode"], tamanho_mm=15.2)
    # QUADRO COMPLEMENTO QR CODE: 0,68 x 4,72 cm @ (15,80 ; 3,36) — texto literal da
    # NT 008, item 2.4.3, disposto em 3 linhas, 6pt, Microsoft Sans Serif normal.
    pdf_comum.desenhar_texto_multilinha(
        c, 158.0, 36.5,
        "A autenticidade desta NFS-e pode ser verificada pela leitura deste código "
        "QR ou pela consulta da chave de acesso no portal nacional da NFS-e",
        largura_mm=47.2, tamanho=6.0, entrelinha_mm=3.3, max_linhas=3,
    )

    # DADOS DA NFS-e: 2,84 x 20,40 cm @ (0,30 ; 1,48)
    ident = campos["identificacao"]
    _campo_identificacao(c, 3.0, 14.8, 153.0, "Chave de Acesso da NFS-e", ident["chave"])
    # Abner (23/12/2026, "grade global"): a 3ª célula de cada linha ocupa as
    # colunas 3+4 mescladas (102mm), não só a coluna 3 (50,9mm) — confirmado por
    # extração vetorial do PDF oficial real (nota 98).
    # Abner (23/12/2026, Prova de Faca — posição absoluta contra a grade oficial
    # v3 da nota 98): o espaçamento de 8mm entre as linhas de identificação
    # estava errado — medido por extração vetorial do PDF oficial real: os
    # passos são de ~7,05-7,06mm (23,28 -> 30,34 -> 37,39mm), não 8mm.
    _campo_identificacao(c, 3.0, 23.3, 50.9, "Número da NFS-e", ident["numero_nfse"])
    _campo_identificacao(c, 54.1, 23.3, 50.9, "Competência da NFS-e", _data(ident["competencia"]))
    _campo_identificacao(c, 105.1, 23.3, 102.0, "Data e Hora da Emissão da NFS-e", _data(ident["dh_emissao_nfse"], com_hora=True))
    _campo_identificacao(c, 3.0, 30.3, 50.9, "Número da DPS", ident["numero_dps"])
    _campo_identificacao(c, 54.1, 30.3, 50.9, "Série da DPS", ident["serie_dps"])
    _campo_identificacao(c, 105.1, 30.3, 102.0, "Data e Hora da Emissão da DPS", _data(ident["dh_emissao_dps"], com_hora=True))
    # Abner (23/12/2026, revisão do analista sobre app_grade_v4_padrao.png):
    # confirmado que o cinza nesta linha fica restrito à coluna 1 (51mm,
    # "Emitente da NFS-e"); "Situação da NFS-e" e "Finalidade" ficam com fundo
    # branco. A exceção de 153mm (3 colunas) descrita antes estava errada —
    # removida também do molde vendorizado (grade_oficial_danfse_v1.json).
    # Abner/coordenador/Gestão/Analista (23/12/2026, v9): o cinza vazava à
    # esquerda e ficava mais largo que o do Fornecedor logo abaixo — agora usa
    # exatamente os mesmos x0/x1 (MARGEM+2, _col4(1)-4), garantindo paridade.
    # Abner (mesma rodada): o cinza também vazava para baixo, invadindo o
    # bloco do Fornecedor — a altura de 8,0mm (nunca medida) passava da linha
    # de fim do cabeçalho (y=44,3mm); corrigida para terminar exatamente nela
    # (44,3 - 37,4 = 6,9mm).
    pdf_comum.desenhar_destaque(c, MARGEM + 2, 37.4, _col4(1) - 4, 6.9, cor=_COR_DESTAQUE, origem="_emitente_situacao_finalidade")
    _campo_identificacao(c, 3.0, 37.4, 50.9, "Emitente da NFS-e", ident["emitente_nfse"])
    _campo_identificacao(c, 54.1, 37.4, 50.9, "Situação da NFS-e", ident["situacao_nfse"])
    _campo_identificacao(c, 105.1, 37.4, 102.0, "Finalidade", ident["finalidade_nfse"])
    # Abner/Prova de Faca (23/12/2026): respiro de 1mm entre blocos é a regra
    # PADRÃO, mas o cabeçalho->Fornecedor é uma exceção documentada e medida
    # (divisória em y=44,3mm, bloco Fornecedor começa em y=44,8mm — só 0,5mm,
    # confirmado por extração vetorial do PDF oficial real) — registrado com
    # origem própria, isento do mínimo de 1mm (ver transicoes_sem_respiro_minimo
    # no molde vendorizado).
    _linha_fim_bloco(c, 44.3)
    pdf_comum.registrar_transicao_bloco(c, 44.3, 44.8, origem="_cabecalho_fim")
    return 44.8


# ------------------------------------------------------------------------- blocos do corpo
def _bloco_participante(c, y, titulo, dados, *, mostrar_indicador_municipal=True, mostrar_simples_nacional=False, respiro_apos: float = 1.0, origem_respiro: str = None) -> float:
    """Abner (23/12/2026, "grade global"): Fornecedor/Adquirente usam a MESMA
    grade de 4 colunas (51mm) do resto do documento — título embutido na coluna 1
    da 1ª linha de dados (mesmo padrão de Tributação Federal/IBS-CBS/Operação),
    não mais título em linha própria. Ordem e rótulos confirmados por extração
    vetorial do PDF oficial real (nota 98), texto literal: (1) [título] |
    "CNPJ/CPF/NIF" | "Indicador Municipal (Inscrição)" | "Telefone"; (2)
    "Nome/Nome Empresarial" (col1+2) | "Município/Sigla UF" | "Código IBGE/CEP";
    (3) "Endereço" (col1+2+3) | "E-mail"; (4, só Fornecedor/Prestador) "Simples
    Nacional na Data de Competência" | "Regime de Apuração Tributária pelo SN"
    (col2+3+4).

    Analista Revisor (23/12/2026, 2ª rodada): a coluna "Indicador Municipal
    (Inscrição)" SEMPRE aparece (valor "-" quando ausente), em Fornecedor E em
    Adquirente — por isso `mostrar_indicador_municipal` não suprime mais a
    coluna (mantido só por compatibilidade de assinatura). NT 008 item 2.4.5
    Nota 2 (p.18) diz que esse campo não existe para o Tomador/Adquirente, mas
    Abner decidiu seguir o layout do portal aqui, por ser só layout ("siga o
    portal", repetido 23/12/2026 duas vezes); divergência sinalizada.

    🟡 Não confirmado em fonte oficial: a linha (4) no documento real mostrado
    ao Abner só tinha 2 campos visíveis (sem o 3º "Reg. Apuração Tributária pelo
    SN p/ IBS/CBS" da NT 008) — pode estar suprimido por estar vazio na nota 98,
    não necessariamente ausente por design; mantido com 2 campos até
    confirmação."""
    n_linhas = 3 + (1 if mostrar_simples_nacional else 0)
    altura = _ALTURA_LINHA * n_linhas
    _bloco(c, y, altura, titulo, altura_titulo=_ALTURA_LINHA)
    yy = _linha_grade(c, y, [
        ("", "", _col4(1)),
        ("CNPJ / CPF / NIF", _doc(dados.get("cnpj_cpf_nif")), _col4(1)),
        ("Indicador Municipal (Inscrição)", dados.get("indicador_municipal"), _col4(1)),
        ("Telefone", _tel(dados.get("telefone")), _col4(1)),
    ])
    yy = _linha_grade(c, yy, [
        ("Nome / Nome Empresarial", dados.get("nome"), _col4(2)),
        ("Município / Sigla UF", dados.get("municipio_uf"), _col4(1)),
        ("Código IBGE / CEP", dados.get("ibge_cep"), _col4(1)),
    ])
    yy = _linha_grade(c, yy, [
        ("Endereço", dados.get("endereco"), _col4(3)),
        ("E-mail", dados.get("email"), _col4(1)),
    ])
    if mostrar_simples_nacional:
        _linha_grade(c, yy, [
            ("Simples Nacional na Data de Competência", dados.get("simples_nacional_data_competencia"), _col4(1)),
            ("Regime de Apuração Tributária pelo SN", dados.get("regime_apuracao_tributaria_sn"), _col4(3)),
        ])
    return _marcar_transicao(c, y + altura, respiro_apos, origem=origem_respiro)


def _texto_ausencia(c, y, texto) -> float:
    """Nota 2 (2.4.5/3.4.1): bloco de tomador/destinatário/intermediário ausente ->
    texto literal, não silêncio.
    Abner (23/12/2026, revisão sobre app_grade_v4_especial.png): linha fina
    (3mm), texto centralizado, SEM negrito — confirmado por extração vetorial do
    PDF oficial real (nota 98): "O DESTINATÁRIO É O PRÓPRIO ADQUIRENTE DA
    OPERAÇÃO" a x0=68,33mm (centralizado na largura útil do documento), altura de
    ~3mm entre avisos consecutivos (sem o respiro extra de 1mm entre blocos,
    que aqui não existe no oficial — exceção documentada no molde vendorizado)."""
    altura = 3.0
    # Abner/Analista (23/12/2026): registrada como célula própria, para a
    # checagem de vazamento vertical do raster não confundir este aviso com a
    # célula de dados vizinha (ex.: "Endereço" do Adquirente), que tem a mesma
    # largura mas está numa linha diferente — sem este registro, a checagem
    # comparava o aviso contra a célula errada e dava falso positivo.
    pdf_comum.registrar_celula(c, MARGEM, y, LARGURA_UTIL, altura, "(aviso de ausência)")
    pdf_comum.desenhar_texto_centralizado(c, MARGEM, LARGURA_UTIL, y + 2.2, texto, tamanho=6.0, negrito=False)
    _linha_fim_bloco(c, y + altura)
    pdf_comum.registrar_transicao_bloco(c, y + altura, y + altura, origem="_aviso_ausencia")
    return y + altura


def _texto_com_descricao(codigo, descricao) -> str:
    """NT 008: "Descrição do CTN/NBS" é "Sem label no DANFSe" — concatenado junto
    com o código, não como campo rotulado à parte."""
    return f"{codigo} - {descricao}" if codigo and descricao else (codigo or "")


def _bloco_servico_padrao(c, y, campos) -> float:
    """NT 008, item 2.1.1 — "Descrição do Código de Tributação Nac./Mun." e
    "Descrição da NBS" são "Sem label no DANFSe" (notas do item 2.4.5): confirmado
    contra o DANFSe real do portal que elas vêm numa linha abaixo do código, sem
    rótulo — não concatenadas com o código na mesma linha."""
    serv = campos["servico"]
    altura = _ALTURA_LINHA * 2
    _bloco(c, y, altura, "Serviço Prestado", altura_titulo=_ALTURA_LINHA)
    yy = _linha_grade(c, y, [
        ("", "", _col4(1)),
        ("Código de Tributação Nacional/Municipal", serv["codigo_tributacao_nacional"], _col4(1)),
        ("Código da NBS", _nbs(serv["codigo_nbs"]), _col4(1)),
        ("Local da Prestação / Sigla UF / País", serv["local_prestacao"], _col4(1)),
    ])
    _linha_grade(c, yy, [
        ("", "", _col4(1)),
        ("", serv["descricao_tributacao"], _col4(1)),
        ("", serv.get("descricao_nbs"), _col4(1)),
        ("", "", _col4(1)),
    ])
    return _marcar_transicao(c, y + altura)


def _bloco_operacao_especial(c, y, campos) -> float:
    """NT 008, item 3.1.1/3.4.1: bloco "Operação/Fornecimento" do DANFSe Especial —
    mínimo de 7 informações (CTN+descrição, NBS+descrição, local da operação,
    descrição da operação). "Descrição do CTN/NBS" é "Sem label no DANFSe":
    confirmado contra o DANFSe real do portal que vêm numa linha abaixo do código,
    sem rótulo — não concatenadas com o código na mesma linha."""
    serv = campos["servico"]
    y0 = y
    altura_cab = _ALTURA_LINHA * 2
    # Abner/coordenador (achado na comparação grade×grade v3: linha azul extra a
    # ~111mm, sem par no oficial): a linha divisória de fim de bloco NÃO pode ser
    # desenhada em y+altura_cab (meio do bloco, logo após as 2 primeiras linhas)
    # — "Descrição da Operação" ainda FAZ PARTE deste mesmo bloco. A linha real
    # só é desenhada mais abaixo, após todo o conteúdo (ver fim da função).
    _bloco(c, y, altura_cab, "Operação / Fornecimento", altura_titulo=_ALTURA_LINHA, desenhar_linha_fim=False)
    yy = _linha_grade(c, y, [
        ("", "", _col4(1)),
        ("Código de Tributação Nacional", _ctn(serv["codigo_tributacao_nacional"]), _col4(1)),
        ("Código da NBS", _nbs(serv["codigo_nbs"]), _col4(1)),
        ("Local da Operação / Sigla UF / País", serv["local_prestacao"], _col4(1)),
    ])
    # Abner (23/12/2026, revisão sobre app_grade_v4_especial.png): a descrição do
    # CTN fica na coluna 1 (embaixo do título do bloco), e a descrição da NBS na
    # coluna 3 (embaixo de "Código da NBS") — confirmado por extração vetorial do
    # PDF oficial real (nota 98, top_mm=104,78: "Locação de Bens Imóveis" em
    # x0=4,2mm/col1, "Locação de imóveis residenciais" em x0=106,2mm/col3).
    # Abner/Prova de Faca (23/12/2026): altura registrada desta linha reduzida de
    # 6,7mm (genérico) para 4,23mm — medido por extração vetorial do PDF oficial
    # real (nota 98): esta linha "sem rótulo" ocupa só 4,23mm antes do próximo
    # conteúdo real (a linha "Descrição da Operação", ver abaixo); manter 6,7mm
    # fazia a checagem de raster atribuir por engano a esta célula estreita
    # (51mm) a primeira palavra do texto livre de largura total, que começa logo
    # abaixo.
    _linha_grade(c, yy, [
        ("", serv["descricao_novo_fato_gerador"] or serv["descricao_tributacao"], _col4(1)),
        ("", "", _col4(1)),
        ("", serv.get("descricao_nbs"), _col4(1)),
        ("", "", _col4(1)),
    ], altura=4.23, deslocamento_valor=2.0)
    # Abner/Prova de Faca (23/12/2026): posição medida por extração vetorial do
    # PDF oficial real (nota 98): "Descrição da Operação" começa 4,23mm abaixo da
    # linha de descrição do CTN/NBS (yy), não 1mm abaixo do fim do bloco inteiro
    # (y0+altura_cab+1, nunca medido — causava um deslocamento de ~3,5mm).
    y = yy + 4.23
    y = _linha_texto_longo(c, y, "Descrição da Operação", serv["descricao_servico"])
    # Abner/Prova de Faca: margem final recalibrada depois do deslocamento do
    # rótulo->texto subir de 2,47 para 5,75mm (correção do vazamento visual) —
    # medido de novo contra a posição absoluta da nota 98 (Imóveis Objeto da
    # Operação em Y=118,89mm). A linha divisória de fim de bloco (suprimida em
    # _bloco() acima) é desenhada aqui, na posição real medida no PDF oficial
    # (118,43mm) — 0,36mm antes do início do bloco seguinte, mesmo respiro
    # genérico usado em _marcar_transicao.
    y_fim_bloco = y - 1.81
    _linha_fim_bloco(c, y_fim_bloco)
    return y_fim_bloco + 0.36


def _bloco_tributacao_municipal(c, y, trib) -> float:
    # 🟡 Não confirmado em fonte oficial para o modelo Padrão (nenhum PDF
    # oficial do Padrão foi medido) — mesma altura de linha aplicada por
    # consistência com o resto do documento.
    altura = _ALTURA_LINHA * 2 + 5.0
    _bloco(c, y, altura, "Tributação Municipal do ISSQN")
    yy = y + 5
    yy = _linha_grade(c, yy, [
        ("Tipo de Tributação do ISSQN", trib["tipo_tributacao_issqn"], _col(1)),
        ("Retenção do ISSQN", trib["retencao_issqn"], _col(1)),
        ("Base de Cálculo", _rs(trib["bc_issqn"]), _col(1)),
    ])
    _linha_grade(c, yy, [
        ("Alíquota Aplicada", _pct(trib["aliquota_aplicada"]), _col(1)),
        ("Desconto Incondicionado", _rs(trib["desconto_incondicionado"]), _col(1)),
        ("Valor do ISSQN Apurado", _rs(trib["issqn_apurado"]), _col(1)),
    ])
    return _marcar_transicao(c, y + altura)


def _bloco_tributacao_federal(c, y, trib) -> float:
    """NT 008, item 2.4.5 "Tributação Federal (Exceto CBS)": IRRF, Contribuição
    Previdenciária, Contribuições Sociais Retidas, PIS/COFINS - Débito Apuração
    Própria. Bloco inteiramente ausente da versão anterior deste módulo."""
    altura = _ALTURA_LINHA * 2
    _bloco(c, y, altura, "Tributação Federal (Exceto CBS)", altura_titulo=_ALTURA_LINHA)
    yy = _linha_grade(c, y, [
        ("", "", _col4(1)),
        ("IRRF", _rs(trib["irrf"]), _col4(1)),
        ("Contribuição Previdenciária - Retida", _rs(trib["contribuicao_previdenciaria_retida"]), _col4(1)),
        ("Contribuições Sociais - Retidas", _rs(trib["contribuicoes_sociais_retidas"]), _col4(1)),
    ])
    _linha_grade(c, yy, [
        ("PIS - Débito Apuração Própria", _rs(trib["pis_debito_apuracao_propria"]), _col4(1)),
        ("COFINS - Débito Apuração Própria", _rs(trib["cofins_debito_apuracao_propria"]), _col4(1)),
        ("Descrição Contrib. Sociais - Retidas", trib["descricao_contrib_sociais_retidas"], _col4(1)),
        ("", "", _col4(1)),
    ])
    # Abner/Prova de Faca (23/12/2026): respiro medido por extração vetorial do
    # PDF oficial real (nota 98) entre Tributação Federal e Tributação IBS/CBS é
    # de ~0mm (ambos em top_mm=152,75) — sem o respiro genérico de 0,36mm aqui.
    return _marcar_transicao(c, y + altura, 0.0, origem="_federal_para_ibscbs")


def _bloco_ibscbs(c, y, ibscbs) -> float:
    """NT 008, item 2.1.10/3.1.1 — 14 campos oficiais, nesta ordem e agrupamento
    (confirmado no vault, NT008.md linha 93/447). Rótulos literais (Analista
    Revisor, 23/12/2026, 2ª rodada: "copie a grafia e os acentos exatamente como
    estão no PDF oficial") confirmados por extração vetorial de texto do PDF
    oficial real (nota 98, grade_oficial_medicoes.json): "CST / cClassTrib";
    "Indicador de Operação / Código IBGE Incidência / Município Incidência /
    Sigla UF"; "Ajustes da Base de Cálculo"; "Base de Cálculo Após Ajustes";
    "Red. Alíquota IBS / Red. Alíquota CBS"; "Alíquota - IBS UF / IBS Mun";
    "Alíq. Efetiva Municipal - IBS"; "Valor Apurado Municipal - IBS"; "Alíq.
    Efetiva Estadual - IBS"; "Valor Apurado Estadual - IBS"; "Valor Total
    Apurado - IBS"; "Alíquota - CBS"; "Alíquota Efetiva - CBS"; "Valor Total
    Apurado - CBS"."""
    altura = _ALTURA_LINHA * 4
    _bloco(c, y, altura, "Tributação IBS / CBS", altura_titulo=_ALTURA_LINHA)
    localidade = f"{ibscbs['indicador_operacao']} / {ibscbs['codigo_localidade_incidencia']} / {ibscbs['municipio_incidencia_uf']}" if ibscbs.get("codigo_localidade_incidencia") else ibscbs.get("indicador_operacao", "")
    reducoes = " / ".join(_pct(v) for v in (ibscbs.get("reducao_aliquota_ibs_uf"), ibscbs.get("reducao_aliquota_ibs_mun"), ibscbs.get("reducao_aliquota_cbs")) if v) or ""
    aliq_ibs_uf_mun = f"{_pct(ibscbs['aliquota_ibs_uf'])} / {_pct(ibscbs['aliquota_ibs_mun'])}"
    yy = _linha_grade(c, y, [
        ("", "", _col4(1)),
        ("CST / cClassTrib", ibscbs["cst_cclasstrib"], _col4(1)),
        ("Indicador de Operação / Código IBGE Incidência / Município Incidência / Sigla UF", localidade, _col4(2)),
    ])
    yy = _linha_grade(c, yy, [
        ("Ajustes da Base de Cálculo", _rs(ibscbs["ajustes_bc"]), _col4(1)),
        ("Base de Cálculo Após Ajustes", _rs(ibscbs["bc_apos_ajustes"]), _col4(1)),
        ("Red. Alíquota IBS / Red. Alíquota CBS", reducoes, _col4(1)),
        ("Alíquota - IBS UF / IBS Mun", aliq_ibs_uf_mun, _col4(1)),
    ])
    yy = _linha_grade(c, yy, [
        ("Alíq. Efetiva Municipal - IBS", _pct(ibscbs["aliq_efetiva_municipal_ibs"]), _col4(1)),
        ("Valor Apurado Municipal - IBS", _rs(ibscbs["valor_apurado_municipal_ibs"]), _col4(1)),
        ("Alíq. Efetiva Estadual - IBS", _pct(ibscbs["aliq_efetiva_estadual_ibs"]), _col4(1)),
        ("Valor Apurado Estadual - IBS", _rs(ibscbs["valor_apurado_estadual_ibs"]), _col4(1)),
    ], altura=_ALTURA_LINHA)
    yy = _linha_grade(c, yy, [
        ("Valor Total Apurado - IBS", _rs(ibscbs["valor_total_apurado_ibs"]), _col4(1)),
        ("Alíquota - CBS", _pct(ibscbs["aliquota_cbs"]), _col4(1)),
        ("Alíquota Efetiva - CBS", _pct(ibscbs["aliquota_efetiva_cbs"]), _col4(1)),
        ("Valor Total Apurado - CBS", _rs(ibscbs["valor_total_apurado_cbs"]), _col4(1)),
    ], altura=_ALTURA_LINHA)
    if ibscbs.get("receita_bruta_sn"):
        altura_sn = _ALTURA_LINHA + 5.0
        _bloco(c, y + altura, altura_sn, "Simples Nacional - IBS/CBS")
        _linha_grade(c, y + altura + 5, [
            ("Receita Bruta (SN)", _rs(ibscbs["receita_bruta_sn"]), _col(1)),
            ("Alíq. Total IBS (SN) / Valor Apurado", f"{_pct(ibscbs['aliq_total_ibs_sn'])} / {_rs(ibscbs['valor_apurado_ibs_sn'])}", _col(1)),
            ("Alíq. CBS (SN) / Valor Apurado", f"{_pct(ibscbs['aliq_cbs_sn'])} / {_rs(ibscbs['valor_apurado_cbs_sn'])}", _col(1)),
        ])
        altura += altura_sn
    return _marcar_transicao(c, y + altura)


def _bloco_imoveis(c, y, imoveis) -> float:
    """NT 008, item 3.1.2/3.4.1: até 5 imóveis exibidos (Nota 5)."""
    if not imoveis:
        return y
    altura_imovel = _ALTURA_LINHA * 3
    altura = altura_imovel * len(imoveis)
    _bloco(c, y, altura, "Imóveis Objeto da Operação", altura_titulo=_ALTURA_LINHA)
    yy = y
    for imovel in imoveis:
        yy = _linha_grade(c, yy, [
            ("", "", _col4(1)),
            ("Código IBGE / Município / Sigla UF", imovel["codigo_ibge_municipio_uf"], _col4(1)),
            ("", "", _col4(1)),
            ("Data de Vencimento Original", _data(imovel["data_vencimento_original"]), _col4(1)),
        ])
        yy = _linha_grade(c, yy, [
            ("Percentual de Copropriedade", _pct(imovel["percentual_copropriedade"]), _col4(1)),
            ("Valor Total da Operação com Bem Imóvel", _rs(imovel["valor_total_operacao_bem_imovel"]), _col4(1)),
            ("Valor Total do Desconto Incondicionado", _rs(imovel["valor_total_desconto_incondicionado"]), _col4(1)),
            ("Valor Total do Desconto Condicionado", _rs(imovel["valor_total_desconto_condicionado"]), _col4(1)),
        ])
        yy = _linha_grade(c, yy, [
            ("CIB(s) / Endereço(s)", imovel.get("cib_endereco"), _col4(3)),
            ("Inscrição(ões) Imobiliária(s)", imovel.get("inscricao_imobiliaria"), _col4(1)),
        ])
    return _marcar_transicao(c, y + altura)


def _bloco_bens_moveis(c, y, bens) -> float:
    if not bens:
        return y
    altura = 5.0 + _ALTURA_LINHA * len(bens)
    _bloco(c, y, altura, "Bens Móveis Objeto da Operação")
    yy = y + 5
    for bem in bens:
        yy = _linha_grade(c, yy, [
            ("NCM", bem["codigo_ncm"], _col(1) / 2),
            ("Descrição", bem["descricao"], _col(2)),
            ("Quantidade", bem["quantidade"], _col(1) / 2),
        ])
    return _marcar_transicao(c, y + altura)


def _bloco_valor_total(c, y, campos) -> float:
    """NT 008, item 2.1.13 (Padrão)/3.1.5 (Especial): Valor da Operação/Serviço;
    Desconto Incondicionado; Desconto Condicionado; Total das Retenções
    (ISSQN/Federais no Padrão, só Federais no Especial); Valor Líquido da NFS-e;
    Total do IBS/CBS; Valor Líquido da NFS-e + IBS/CBS."""
    vt = campos["valor_total"]
    # Analista Revisor (23/12/2026, 2ª rodada): no PDF oficial real (nota 98,
    # modelo Especial) estes 3 rótulos aparecem em CAIXA ALTA — "VALOR DA OPER.
    # / FORNECIMENTO", "VALOR LÍQUIDO DA NFS-e", "VALOR LÍQUIDO DA NFS-e +
    # IBS/CBS" — os demais ("Desconto Incondicionado/Condicionado", "Total das
    # Retenções...", "Total do IBS/CBS") ficam em caixa normal, como já estavam.
    # 🟡 Não confirmado em fonte oficial: não há PDF oficial do modelo Padrão
    # medido da mesma forma — o rótulo equivalente do Padrão ("Valor da
    # Operação/Serviço") NÃO foi colocado em caixa alta, para não presumir algo
    # não confirmado.
    rotulo_operacao = "Valor da Operação/Serviço" if campos["modelo"] == "padrao" else "VALOR DA OPER. / FORNECIMENTO"
    rotulo_retencoes = "Total das Retenções (ISSQN/Federais)" if campos["modelo"] == "padrao" else "Total das Retenções Federais"
    altura = _ALTURA_LINHA * 2
    _bloco(c, y, altura, "Valor Total da NFS-e", altura_titulo=_ALTURA_LINHA)
    yy = _linha_grade(c, y, [
        ("", "", _col4(1)),
        (rotulo_operacao, _rs(vt["valor_operacao_servico"]), _col4(1)),
        ("Desconto Incondicionado", _rs(vt["desconto_incondicionado"]), _col4(1)),
        ("Desconto Condicionado", _rs(vt["desconto_condicionado"]), _col4(1)),
    ])
    # Abner/Prova de Faca (23/12/2026): exceção confirmada por extração vetorial
    # do PDF oficial real (pg.rects, nota 98) — a célula "Valor Líquido da NFS-e +
    # IBS/CBS" tem destaque cinza próprio, restrito à coluna 4 (não à coluna 1,
    # como as demais; e não a linha inteira, suposição anterior já corrigida).
    # Abner/coordenador/Gestão/Analista (23/12/2026, v9): recuo lateral
    # deliberado de 2mm de cada lado (mesmo recuo_lateral_cinza_deliberado_mm),
    # antes media 51mm flush na borda direita da moldura.
    pdf_comum.desenhar_destaque(c, MARGEM + _col4(3) + 2, yy, _col4(1) - 4, _ALTURA_LINHA, cor=_COR_DESTAQUE, origem="_valor_liquido_ibscbs")
    _linha_grade(c, yy, [
        (rotulo_retencoes, _rs(vt["total_retencoes"]), _col4(1)),
        ("VALOR LÍQUIDO DA NFS-e", _rs(vt["valor_liquido_nfse"]), _col4(1)),
        ("Total do IBS/CBS", _rs(vt["total_ibscbs"]), _col4(1)),
        ("VALOR LÍQUIDO DA NFS-e + IBS/CBS", _rs(vt["valor_liquido_nfse_mais_ibscbs"]), _col4(1)),
    ])
    return _marcar_transicao(c, y + altura)


def _bloco_informacoes_complementares(c, y, campos) -> float:
    if not campos.get("informacoes_complementares") and not campos.get("totais_aproximados_tributos"):
        return y
    # A altura depende do texto (quebra de linha), então calcula-se primeiro em uma
    # posição de rascunho e só depois desenha-se o quadro com a altura real.
    y0 = y
    # Abner/coordenador (achado na v5: título "INFORMAÇÕES COMPLEMENTARES"
    # sobreposto à 1ª linha do texto): respiro de 5,0mm nunca foi medido —
    # medido por extração vetorial do PDF oficial real (nota 98): título em
    # top_mm=193,68, 1ª linha do texto em top_mm=197,91, respiro de 4,23mm.
    y_rascunho = y0 + 7.23
    if campos.get("informacoes_complementares"):
        # Abner/coordenador (achado na v5): confirmado por extração vetorial do
        # PDF oficial real (nota 98) que o texto começa com o prefixo literal
        # "Inf. Cont.: " antes do conteúdo de xInfComp.
        texto = "Inf. Cont.: " + campos["informacoes_complementares"]
        y_ini = y_rascunho
        altura = pdf_comum.desenhar_texto_multilinha(c, MARGEM + 2, y_rascunho, texto,
                                                       largura_mm=LARGURA_UTIL - 4, tamanho=_TAMANHO_CONTEUDO,
                                                       entrelinha_mm=3.0, max_linhas=8)
        y_rascunho += max(altura, 3.0) + 1
        pdf_comum.registrar_celula(c, MARGEM + 2, y_ini, LARGURA_UTIL - 4, y_rascunho - y_ini, "Informações Complementares")
    if campos.get("totais_aproximados_tributos"):
        texto = campos["totais_aproximados_tributos"]
        y_ini = y_rascunho
        altura = pdf_comum.desenhar_texto_multilinha(c, MARGEM + 2, y_rascunho, texto,
                                                       largura_mm=LARGURA_UTIL - 4, tamanho=_TAMANHO_CONTEUDO,
                                                       entrelinha_mm=3.0, max_linhas=3)
        y_rascunho += max(altura, 3.0) + 1
        pdf_comum.registrar_celula(c, MARGEM + 2, y_ini, LARGURA_UTIL - 4, y_rascunho - y_ini, "Totais Aproximados dos Tributos")
    altura_total = (y_rascunho - y0) + 1
    # Abner/coordenador (achado na comparação grade×grade v3: linha azul extra a
    # ~228,7mm, sem par no oficial): o PDF oficial real da nota 98 NÃO tem
    # nenhuma linha divisória entre o fim de "Tributação IBS/CBS"/"Valor Total
    # da NFS-e" (última linha medida, 193,15mm) e o topo da caixa de rodapé
    # (280,74mm) — confirmado por extração vetorial (grade_oficial_medicoes.json,
    # linhas_reais_mm). "Informações Complementares" termina sem borda própria.
    _bloco(c, y0, altura_total, "Informações Complementares", desenhar_linha_fim=False)
    y_proximo = y0 + altura_total + 2
    pdf_comum.registrar_transicao_bloco(c, y0 + altura_total, y_proximo)
    return y_proximo


def _bloco_rodape(c, y, campos) -> float:
    """Bloco final do DANFSe, após "Informações Complementares" com bom espaço
    (Abner, 23/12/2026, imagem anexa): "DATA CIENTIFICAÇÃO" / "IDENTIFICAÇÃO E
    ASSINATURA" / "Nº NFS-e / CHAVE NFS-e" — uma tabelinha com borda própria (as
    3 colunas são separadas por linha vertical, diferente do resto do documento,
    que usa só a moldura externa) — reproduz literalmente o que o Abner anexou."""
    # Abner/Prova de Faca (23/12/2026): colunas confirmadas por extração vetorial
    # do PDF oficial real (nota 98) — col1(51mm)/col2(51mm)/col3+4 mescladas
    # (102mm), NÃO 3 colunas iguais (~68mm) como estava antes.
    ident = campos["identificacao"]
    chave_nfse = f"{ident.get('numero_nfse', '')} / {ident.get('chave', '')}".strip(" /")
    # Abner/coordenador (achado na comparação grade×grade v3: linhas vermelhas do
    # rodapé oficial em 280,74mm/287,82mm sem par azul): a altura de 9,0mm
    # (6,0+3,0, nunca medida) estava errada — medida real por extração vetorial
    # do PDF oficial (nota 98): 287,82 - 280,74 = 7,08mm.
    altura = 7.08
    # Abner/coordenador/Gestão/Analista (23/12/2026, v8): caixa do rodapé recuada
    # 2mm de cada lado em relação à moldura externa — decisão deliberada do
    # Abner (o oficial mede 1,44mm de recuo; ver "rodape_recuo_lateral_mm" no
    # molde), sem mudar a altura/Y (já confirmados contra o oficial). Col1/col2
    # mantêm 51mm cada (igual ao resto do documento); a 3ª coluna (chave) absorve
    # os 4mm a menos (98mm em vez de 102mm).
    _recuo_rodape = 2.0
    x0 = MARGEM + _recuo_rodape
    largura_caixa = LARGURA_UTIL - 2 * _recuo_rodape
    col3 = largura_caixa - 2 * _col4(1)
    pdf_comum.desenhar_moldura(c, x0, y, largura_caixa, altura)
    pdf_comum.desenhar_linha_vertical(c, x0 + _col4(1), y, altura)
    pdf_comum.desenhar_linha_vertical(c, x0 + 2 * _col4(1), y, altura)
    _linha_grade(c, y, [
        ("DATA CIENTIFICAÇÃO:", SEM_TRACO, _col4(1)),
        ("IDENTIFICAÇÃO E ASSINATURA", SEM_TRACO, _col4(1)),
    ], x_inicio=x0 + 2)
    # Chave de acesso completa (44 dígitos) não cabe em 7pt na 3ª coluna — fonte
    # menor (6pt), igual ao conteúdo do bloco de identificação (item 2.4.3).
    x3 = x0 + 2 + 2 * _col4(1)
    # Abner/Analista (achado na comparação grade×grade): esta 3ª coluna não
    # tinha célula registrada — o raster da Prova de Faca não tinha como
    # conferir o rótulo/valor dela (nem vazamento horizontal nem vertical).
    pdf_comum.registrar_celula(c, x3, y, col3, altura, "Nº NFS-e / CHAVE NFS-e")
    pdf_comum.desenhar_texto(c, x3, y + 3.0, "Nº NFS-e / CHAVE NFS-e", tamanho=_TAMANHO_ROTULO, negrito=True)
    pdf_comum.desenhar_texto_clip(c, x3, y + altura - 1.0, chave_nfse or "-", largura_mm=col3 - 3,
                                   tamanho=6.0, conteudo=True)
    return y + altura


def gerar_pdf_danfse_bytes(campos: dict) -> bytes:
    """Como `gerar_pdf_danfse`, mas devolve os bytes do PDF em memória (mesmo
    padrão de `adge_nf.danfe_nfe.gerar_pdf_danfe`, usado pelo botão da tela de
    resultado em busca.py)."""
    buf = io.BytesIO()
    gerar_pdf_danfse(campos, buf)
    return buf.getvalue()


def gerar_pdf_danfse(campos: dict, caminho_pdf) -> None:
    """Gera o PDF do DANFSe (Padrão ou Especial, conforme campos['modelo']) no
    caminho (ou buffer) dado. `campos` vem de
    `adge_nf.danfse.extrair_campos_danfse`.

    Prova de Faca (Abner, 23/12/2026; plano aprovado pela Gestão/Analista em
    `/mnt/project-files/plano_prova_de_faca.md`): o PDF é sempre desenhado
    primeiro num buffer em memória, nunca diretamente no destino final — as duas
    conferências (vetorial + posição de texto por célula) rodam nesse buffer, e
    só se AMBAS passarem o conteúdo é gravado em `caminho_pdf`. Se qualquer uma
    falhar, `ErroProvaDeFaca` é levantada e NADA é escrito no destino — nunca um
    PDF fora do molde oficial chega à tela ou ao disco."""
    suprimidos = blocos_suprimidos(campos)
    _buf_prova_de_faca = io.BytesIO()
    c = pdf_comum.novo_canvas_a4(_buf_prova_de_faca)
    pdf_comum.iniciar_registro(c)
    # Abner/coordenador/analista (v8): fila de linhas divisórias de fim de
    # bloco — ver docstring de `_linha_fim_bloco`. Desenhadas de verdade só
    # depois de todos os fundos cinza do corpo, pra ficarem sempre por cima.
    c._linhas_divisorias_pendentes = []

    if campos.get("cancelada"):
        pdf_comum.desenhar_marca_dagua(c, "NFS-e CANCELADA")  # NT 008, item 2.5.1
    elif campos.get("substituida_chave"):
        pdf_comum.desenhar_marca_dagua(c, "NFS-e SUBSTITUÍDA")  # NT 008, item 2.5.2

    y = _cabecalho(c, campos)
    titulo_prestador = "Prestador / Fornecedor" if campos["modelo"] == "padrao" else "Fornecedor"
    titulo_tomador = "Tomador / Adquirente" if campos["modelo"] == "padrao" else "Adquirente"
    mostrar_ind_mun = "indicador_municipal" not in suprimidos

    # Abner/Prova de Faca (23/12/2026): respiros medidos por extração vetorial do
    # PDF oficial real (nota 98) — 0,36mm entre Fornecedor e Adquirente, 0mm entre
    # Adquirente e o aviso de ausência de Destinatário (ver _marcar_transicao).
    y = _bloco_participante(c, y, titulo_prestador, campos["prestador"], mostrar_indicador_municipal=mostrar_ind_mun, mostrar_simples_nacional=True, respiro_apos=0.36, origem_respiro="_fornecedor_para_adquirente")

    if "tomador" not in suprimidos:
        y = _bloco_participante(c, y, titulo_tomador, campos["tomador"], mostrar_indicador_municipal=mostrar_ind_mun, respiro_apos=0.0, origem_respiro="_adquirente_para_ausencia")
    else:
        # NT 008, Nota 2 (2.4.5/3.4.1): ausência -> texto literal, nunca silêncio.
        # Abner (23/12/2026): o texto usa o mesmo nome do bloco (titulo_tomador),
        # nunca "TOMADOR/ADQUIRENTE" fixo — no Especial o bloco é só "Adquirente".
        y = _texto_ausencia(c, y, f"{titulo_tomador.upper()} DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e")

    if "destinatario" not in suprimidos:
        y = _bloco_participante(c, y, "Destinatário da Operação", campos["destinatario"], mostrar_indicador_municipal=mostrar_ind_mun)
    elif campos.get("destinatario_e_proprio_tomador"):
        # NT 008, Nota 3: texto literal exato quando destinatário == tomador/adquirente.
        # Abner (23/12/2026, revisão): confirmado por extração vetorial do PDF
        # oficial real (nota 98, Especial, bloco "Adquirente"): "O DESTINATÁRIO É
        # O PRÓPRIO ADQUIRENTE DA OPERAÇÃO" — sem "TOMADOR/". No Padrão (bloco
        # "Tomador / Adquirente") o texto segue o mesmo nome do bloco.
        y = _texto_ausencia(c, y, f"O DESTINATÁRIO É O PRÓPRIO {titulo_tomador.upper()} DA OPERAÇÃO")
    else:
        y = _texto_ausencia(c, y, "DESTINATÁRIO DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e")

    if "intermediario" not in suprimidos:
        y = _bloco_participante(c, y, "Intermediário da Operação", campos["intermediario"], mostrar_indicador_municipal=mostrar_ind_mun)
    else:
        y = _texto_ausencia(c, y, "INTERMEDIÁRIO DA OPERAÇÃO NÃO IDENTIFICADO NA NFS-e")

    if campos["modelo"] == "especial":
        y = _bloco_operacao_especial(c, y, campos)
        y = _bloco_imoveis(c, y, campos.get("imoveis", []))
        y = _bloco_bens_moveis(c, y, campos.get("bens_moveis", []))
    else:
        y = _bloco_servico_padrao(c, y, campos)

    if "tributacao_municipal" not in suprimidos:
        y = _bloco_tributacao_municipal(c, y, campos["tributacao_municipal"])
    # NT 008, Nota 4 (2.4.5): quando não há incidência de ISSQN no Padrão, mostrar o
    # texto literal em vez de simplesmente omitir o bloco.
    elif campos["modelo"] == "padrao" and campos.get("tributacao_municipal") is None:
        y = _texto_ausencia(c, y, "TRIBUTAÇÃO MUNICIPAL (ISSQN) - OPERAÇÃO NÃO SUJEITA AO ISSQN")

    if campos.get("tributacao_federal"):
        y = _bloco_tributacao_federal(c, y, campos["tributacao_federal"])

    if "ibscbs" not in suprimidos:
        y = _bloco_ibscbs(c, y, campos["ibscbs"])

    y = _bloco_valor_total(c, y, campos)
    y = _bloco_informacoes_complementares(c, y, campos)

    # Abner/coordenador/analista (v8): só agora, depois de todos os fundos
    # cinza do corpo (nenhum fundo cinza aparece no rodapé), desenha de
    # verdade as linhas divisórias enfileiradas por `_linha_fim_bloco` — assim
    # elas ficam sempre por cima de qualquer preenchimento, mesmo nos 2 casos
    # de respiro oficial zero (Adquirente→ausência, Federal→IBS/CBS).
    for _x, _y, _largura in c._linhas_divisorias_pendentes:
        pdf_comum.desenhar_linha(c, _x, _y, _largura)

    # Abner (23/12/2026): bom espaço entre "Informações Complementares" e o bloco
    # final de ciência/assinatura. Revisão (mesmo dia, sobre app_grade_v4_especial.png):
    # no oficial o rodapé fica colado perto do fim da página A4 (Y fixo), com
    # espaço em branco acima quando o conteúdo é curto — não logo após o
    # conteúdo. Se o conteúdo for tão longo que já passou dessa posição (caso
    # raro), o rodapé segue imediatamente após o conteúdo, sem sobrepor nada.
    y = max(y + 2.0, _Y_RODAPE_FIXO_MM)
    y = _bloco_rodape(c, y, campos)

    # Moldura externa única ao redor de todo o documento (logo incluso) — desenhada
    # por último porque só agora se sabe a altura final; como é só contorno (sem
    # preenchimento), não cobre nada do que já foi desenhado. Fecha em
    # `_Y_MOLDURA_FECHA_MM` (medido no oficial), não logo após o conteúdo do
    # rodapé — mesmo raciocínio do `_Y_RODAPE_FIXO_MM` acima.
    # Abner/coordenador/analista (achado na v7: moldura também começa mais alto
    # no oficial): medido vetorialmente DIRETO no PDF oficial real (nota 98,
    # page.rects, único retângulo com stroke=True) — topo em 1,76mm, não 3,0mm.
    # Só a moldura externa sobe; `MARGEM` (3,0) continua regendo as laterais e
    # todo o conteúdo/grade interna, que já bate 14/14 com o oficial e não deve
    # ser deslocada.
    _Y_MOLDURA_ABRE_MM = 1.76
    y_fecha_moldura = max(y, _Y_MOLDURA_FECHA_MM)
    pdf_comum.desenhar_moldura(c, MARGEM, _Y_MOLDURA_ABRE_MM, LARGURA_UTIL, y_fecha_moldura - _Y_MOLDURA_ABRE_MM)

    c.showPage()
    c.save()

    registro = pdf_comum.registro(c)
    danfse_prova_de_faca.conferir_vetorial(registro)
    # Abner (23/12/2026): para a nota 98 especificamente (a usada para medir a
    # grade oficial v3), a grade gerada precisa coincidir célula a célula com a
    # oficial — checagem de posição Y absoluta, não só relativa. Para qualquer
    # outra nota, esta função não faz nada (se auto-restringe pela chave de
    # acesso).
    danfse_prova_de_faca.conferir_posicao_absoluta(registro, campos["identificacao"]["chave"])
    # 🟡 Limitação conhecida, documentada (não confirmada como ideal, só como
    # suficiente por ora): a checagem de posição de texto por célula não roda
    # quando há marca d'água (NFS-e CANCELADA/SUBSTITUÍDA) — o texto da marca é
    # desenhado girado 45°, e a extração de palavras do pdfplumber projeta a
    # caixa de cada caractere rotacionado na página, gerando posições (x0/x1)
    # muito fora de qualquer célula por DESIGN (é decorativo, cobre a página
    # toda), não por um vazamento real de texto de um campo. A conferência
    # vetorial (molde, cores, respiros) continua rodando normalmente mesmo
    # nesse caso.
    # Abner (23/12/2026): a mudança de altura dos avisos de ausência (texto_ausencia,
    # 7mm->3mm) reposicionou o conteúdo abaixo o bastante para cruzar a faixa
    # diagonal da marca d'água em alguns casos, confirmando que o mesmo problema
    # de projeção de caractere rotacionado do pdfplumber (já documentado acima
    # para conferir_raster) também garante falso positivo em conferir_rotulos
    # (extract_text entrelaça fragmentos da marca d'água no texto corrido) —
    # mesma exceção aplicada aqui.
    if not campos.get("cancelada") and not campos.get("substituida_chave"):
        danfse_prova_de_faca.conferir_raster(_buf_prova_de_faca, registro)
        danfse_prova_de_faca.conferir_rotulos(_buf_prova_de_faca, modelo=campos["modelo"])
        danfse_prova_de_faca.conferir_rotulos_literais(_buf_prova_de_faca)

    conteudo = _buf_prova_de_faca.getvalue()
    if hasattr(caminho_pdf, "write"):
        caminho_pdf.write(conteudo)
    else:
        Path(caminho_pdf).write_bytes(conteudo)
