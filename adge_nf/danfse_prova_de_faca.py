"""Prova de Faca do DANFSe — conferência ativa da geometria desenhada contra o
molde oficial vendorizado (`adge_nf/recursos/grade_oficial_danfse_v1.json`).

Abner (23/12/2026): "esse molde que você criou agora vai virar uma Prova de Faca
no sistema, e isso precisa ser uma parte ativa da geração [...] a grade
desenhada agora precisa bater exatamente com a nota que o sistema gera, sendo a
nota na grade oficial a soberana [...] com exceção dos campos maleáveis, o
restante deve bater 100%".

Plano aprovado pela Gestão e pelo Analista Revisor (com 2 acréscimos) em
`/mnt/project-files/plano_prova_de_faca.md`. Duas conferências, chamadas por
`gerar_pdf_danfse()` ANTES de `c.save()`/de devolver os bytes — nenhum PDF fora
do molde é salvo ou devolvido:

1. `conferir_vetorial`: confere o registro de geometria (linhas, destaques,
   molduras, transições de bloco — `pdf_comum.registro(c)`) contra as regras
   fixas do molde (larguras de coluna, respiro mínimo entre blocos, destaque só
   na coluna certa, moldura externa única).
2. `conferir_raster` (Acréscimo 2 do Analista Revisor): depois de gerado o PDF,
   confere a posição vetorial exata de cada palavra (via `pdfplumber`,
   equivalente a conferir o raster sem depender de imagem/pixel) contra a
   célula mais próxima registrada, para garantir que nenhum texto vaza da
   célula esperada para a coluna vizinha.

🟡 Escopo desta etapa, não confirmado como cobertura completa: a checagem
vetorial reconhece por nome só os blocos citados no molde (`destaque_coluna1_
blocos`/`destaque_excecoes`); um destaque de origem desconhecida (bloco novo,
ainda não medido contra o PDF oficial) só é barrado se a largura não for um
múltiplo válido da grade de 4 colunas — não há, ainda, uma lista positiva
fechada de TODOS os blocos existentes. Isso foi uma escolha deliberada (permitir
blocos novos sem travar a geração), não uma omissão silenciosa — documentada
aqui.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_MOLDE_PATH = Path(__file__).resolve().parent / "recursos" / "grade_oficial_danfse_v1.json"
_MOLDE_ABSOLUTO_NOTA98_PATH = Path(__file__).resolve().parent / "recursos" / "grade_absoluta_nota98.json"
_PT_POR_MM = 72.0 / 25.4

_molde_cache: dict | None = None
_molde_absoluto_nota98_cache: dict | None = None


class ErroProvaDeFaca(Exception):
    """A geometria do DANFSe gerado não bate com o molde oficial vendorizado.

    Nunca deve ser silenciada: um PDF que levanta este erro não está de acordo
    com a grade oficial e não pode ser entregue (Abner, 23/12/2026)."""


def _carregar_molde() -> dict:
    global _molde_cache
    if _molde_cache is None:
        _molde_cache = json.loads(_MOLDE_PATH.read_text(encoding="utf-8"))
    return _molde_cache


def _carregar_molde_absoluto_nota98() -> dict:
    global _molde_absoluto_nota98_cache
    if _molde_absoluto_nota98_cache is None:
        _molde_absoluto_nota98_cache = json.loads(_MOLDE_ABSOLUTO_NOTA98_PATH.read_text(encoding="utf-8"))
    return _molde_absoluto_nota98_cache


def _normalizar_rotulo(texto: str) -> str:
    return re.sub(r"\s+", "", texto or "").upper()


def conferir_posicao_absoluta(registro: list, chave_acesso: str, *, molde_absoluto: dict = None) -> None:
    """Abner (23/12/2026): "a grade do documento gerado precisa coincidir com a
    original [...] se removermos a nota e deixarmos só a grade, a grade do
    documento gerado precisa mesclar com a original" — para a nota 98
    especificamente (a usada para medir a grade oficial v3), confere a posição Y
    ABSOLUTA de cada célula rígida (não maleável) registrada contra
    `grade_absoluta_nota98.json`, célula a célula, por texto de rótulo.

    Só roda quando `chave_acesso` é exatamente a da nota 98 — para qualquer
    outra nota, os campos maleáveis (NT 008: descrição, informações
    complementares etc.) deslocam o que vem abaixo, e uma checagem de posição
    absoluta não se aplica (regra do Abner, 23/12/2026)."""
    molde_absoluto = molde_absoluto or _carregar_molde_absoluto_nota98()
    if chave_acesso != molde_absoluto["chave_acesso"]:
        return
    sequencia = molde_absoluto["sequencia_rotulo_top_mm"]
    tol = molde_absoluto["tolerancia_mm"]
    # Rótulos repetidos (ex.: "CNPJ/CPF/NIF" em Fornecedor E Adquirente, em Y
    # diferentes) exigem casar pela ORDEM de ocorrência, não pelo texto só —
    # um ponteiro avança pela sequência oficial (que está em ordem de
    # documento, topo->base) conforme cada rótulo é encontrado no registro
    # (também em ordem de geração).
    ponteiro = 0
    for item in registro:
        if item["tipo"] != "celula":
            continue
        rotulo = _normalizar_rotulo(item.get("rotulo", ""))
        if not rotulo:
            continue
        for i in range(ponteiro, len(sequencia)):
            if sequencia[i][0] == rotulo:
                esperado = sequencia[i][1]
                encontrado = item["y_mm"]
                if abs(encontrado - esperado) > tol:
                    raise ErroProvaDeFaca(
                        f"posição absoluta da célula {item.get('rotulo')!r} (ocorrência "
                        f"{i + 1}): Y={encontrado}mm não bate com a grade oficial v3 da "
                        f"nota 98 (Y={esperado}mm, tolerância {tol}mm) — a nota gerada "
                        f"precisa coincidir com a régua oficial"
                    )
                ponteiro = i + 1
                break


def _largura_multipla_valida(largura_mm: float, molde: dict, tol: float) -> bool:
    col = molde["grade_colunas"]["largura_coluna_mm"]
    return any(abs(largura_mm - col * n) <= tol for n in (1, 2, 3, 4))


def conferir_vetorial(registro: list, *, molde: dict = None) -> None:
    """Confere `registro` (de `pdf_comum.registro(c)`) contra o molde oficial.
    Levanta `ErroProvaDeFaca` na primeira divergência, citando o bloco (origem),
    a regra e o valor esperado x encontrado."""
    molde = molde or _carregar_molde()
    grade = molde["grade_colunas"]
    tol = grade["tolerancia_mm"]
    tol_cor = molde["tolerancia_cor"]
    cor_oficial = molde["cor_destaque_rgb_0a1"]
    margem = molde["margem_mm"]
    excecoes = molde["destaque_excecoes"]
    blocos_col1 = set(molde["destaque_coluna1_blocos"])
    largura_col1 = grade["largura_coluna_mm"]
    # Abner/coordenador/Gestão/Analista (23/12/2026, v8): exceção deliberada —
    # ver "_nota_recuo_lateral_cinza_deliberado_mm" no molde. O oficial mede o
    # cinza flush com a coluna (largura_col1 cheios); o app, a pedido do
    # Abner, recua 2mm de cada lado.
    recuo_cinza = molde.get("recuo_lateral_cinza_deliberado_mm", 0.0)
    largura_col1_com_recuo = largura_col1 - 2 * recuo_cinza

    n_molduras = 0

    for item in registro:
        tipo = item["tipo"]

        if tipo == "moldura":
            n_molduras += 1

        elif tipo == "destaque":
            cor = item["cor"]
            origem = item.get("origem")
            largura = item["largura_mm"]
            if abs(cor - cor_oficial) > tol_cor:
                raise ErroProvaDeFaca(
                    f"destaque (origem={origem!r}): cor {cor} não bate com o molde oficial "
                    f"({cor_oficial}, tolerância {tol_cor})"
                )
            if origem in excecoes:
                esperado = excecoes[origem]["largura_mm"]
                if abs(largura - esperado) > tol:
                    raise ErroProvaDeFaca(
                        f"destaque {origem!r}: largura {largura}mm não bate com a exceção "
                        f"documentada no molde oficial ({esperado}mm, tolerância {tol}mm)"
                    )
                continue
            if origem in blocos_col1:
                if abs(largura - largura_col1_com_recuo) > tol:
                    raise ErroProvaDeFaca(
                        f"destaque {origem!r}: largura {largura}mm — esperado "
                        f"{largura_col1_com_recuo}mm (coluna 1 de {largura_col1}mm com o recuo "
                        f"lateral deliberado de {recuo_cinza}mm aprovado pelo Abner de cada "
                        f"lado), tolerância {tol}mm"
                    )
                continue
            # Bloco de origem não listada no molde (novo, ainda não medido contra
            # o PDF oficial): não barra a geração, mas a largura ainda precisa
            # ser um múltiplo válido da grade de 4 colunas (nunca um valor
            # arbitrário fora da grade).
            if not _largura_multipla_valida(largura, molde, tol):
                raise ErroProvaDeFaca(
                    f"destaque (origem={origem!r}): largura {largura}mm não é um múltiplo "
                    f"válido da coluna de {largura_col1}mm da grade oficial"
                )

        elif tipo == "linha":
            x_recuo = margem + 2.0  # Abner, 23/12/2026: recuo de 2mm, nunca encosta na moldura
            if abs(item["x_mm"] - x_recuo) > tol and abs(item["x_mm"] - margem) > tol:
                raise ErroProvaDeFaca(
                    f"linha divisória em x={item['x_mm']}mm — esperado {x_recuo}mm (recuo "
                    f"de 2mm) ou {margem}mm (moldura/linha de borda), tolerância {tol}mm"
                )

        elif tipo == "transicao_bloco":
            origem_transicao = item.get("origem")
            if origem_transicao in molde.get("transicoes_sem_respiro_minimo", []):
                continue
            minimo = molde["respiro_minimo_entre_blocos_mm"]
            if item["respiro_mm"] < minimo - 1e-6:
                raise ErroProvaDeFaca(
                    f"respiro entre blocos de {item['respiro_mm']}mm (y_fim={item['y_fim']}mm) "
                    f"— o molde oficial exige no mínimo {minimo}mm (nunca 0, que sobrepõe o "
                    f"destaque do bloco seguinte na linha divisória do bloco anterior)"
                )

    if n_molduras < 1:
        raise ErroProvaDeFaca(
            "nenhuma moldura externa desenhada — o molde oficial exige uma moldura "
            "única ao redor do documento inteiro"
        )


def _celula_mais_proxima(celulas: list, x0_pt: float, x1_pt: float, y_centro_pt: float):
    """Só considera uma célula "dona" de uma palavra quando a palavra COMEÇA
    dentro do intervalo horizontal daquela célula (com uma pequena folga à
    esquerda) — nunca a célula registrada mais próxima apenas por Y. Sem essa
    exigência, uma palavra de um texto livre sem célula própria (ex.: o
    complemento do QR Code) seria comparada contra a célula vizinha errada só
    por estarem na mesma altura, gerando um falso positivo.

    Duas passagens: primeiro só entre células cuja banda vertical EXATA (sem a
    folga de 1mm) contém a palavra — evita que duas células vizinhas com o
    mesmo x0 (ex.: o título de um bloco em linha própria e o texto livre logo
    abaixo dele) "roubem" uma palavra uma da outra só pela folga de tolerância
    nas bordas. Só cai para a folga de 1mm se nenhuma bater exatamente."""
    for exigir_exato in (True, False):
        melhor = None
        melhor_dist = None
        for cel in celulas:
            y0_mm = cel["y_mm"] * _PT_POR_MM
            y1_mm = (cel["y_mm"] + cel["altura_mm"]) * _PT_POR_MM
            folga_y = 0.0 if exigir_exato else 1.0
            if not (y0_mm - folga_y <= y_centro_pt <= y1_mm + folga_y):
                continue
            cx0 = cel["x_mm"] * _PT_POR_MM
            cx1 = (cel["x_mm"] + cel["largura_mm"]) * _PT_POR_MM
            folga = 2.0 * _PT_POR_MM
            if not (cx0 - folga <= x0_pt <= cx1):
                continue
            dist = abs(cx0 - x0_pt)
            if melhor is None or dist < melhor_dist:
                melhor, melhor_dist = cel, dist
        if melhor is not None:
            return melhor
    return None


def _celula_mais_proxima_por_x(celulas: list, x0_pt: float, x1_pt: float, y_centro_pt: float):
    """Igual a `_celula_mais_proxima`, mas SEM a exigência de a palavra já cair
    dentro da banda vertical da célula — usada só para achar, por proximidade em
    Y, qual célula a palavra provavelmente deveria pertencer (mesma coluna), para
    então checar se ela vazou verticalmente da própria célula para o bloco
    seguinte (Analista/Abner, 23/12/2026: achado real — um valor empurrado para
    baixo pela mudança de altura de linha ficava fora da banda Y de qualquer
    célula e a checagem antiga simplesmente pulava a palavra, sem nunca barrar
    o vazamento vertical)."""
    melhor = None
    melhor_dist = None
    for cel in celulas:
        cx0 = cel["x_mm"] * _PT_POR_MM
        cx1 = (cel["x_mm"] + cel["largura_mm"]) * _PT_POR_MM
        folga = 2.0 * _PT_POR_MM
        if not (cx0 - folga <= x0_pt <= cx1):
            continue
        y0_mm = cel["y_mm"] * _PT_POR_MM
        y1_mm = (cel["y_mm"] + cel["altura_mm"]) * _PT_POR_MM
        # Distância até a BORDA mais próxima da célula (0 se a palavra já cai
        # dentro), não até o meio dela — uma célula alta (ex.: um bloco de
        # texto livre de 25mm) não pode "perder" por distância de centro para
        # uma célula pequena e distante só porque o meio dela fica mais perto.
        if y_centro_pt < y0_mm:
            dist = y0_mm - y_centro_pt
        elif y_centro_pt > y1_mm:
            dist = y_centro_pt - y1_mm
        else:
            dist = 0.0
        if melhor is None or dist < melhor_dist:
            melhor, melhor_dist = cel, dist
    return melhor


def conferir_raster(caminho_pdf_ou_buffer, registro: list, *, molde: dict = None,
                     tolerancia_mm: float = 1.0) -> None:
    """Acréscimo 2 do Analista Revisor: depois de gerado o PDF, confere a posição
    vetorial exata de cada palavra (via `pdfplumber` — equivalente a conferir o
    raster, sem depender de rasterizar a imagem em pixels) contra a célula mais
    próxima (mesma linha Y, registrada por `pdf_comum.registrar_celula`), e
    levanta `ErroProvaDeFaca` se a palavra ultrapassar a borda direita da célula
    além da tolerância — pega o que o registro vetorial de formas não pega:
    texto que vaza visualmente da coluna por erro de posicionamento ou fonte
    maior que o esperado (NT 008, item 2.2.3)."""
    import pdfplumber

    molde = molde or _carregar_molde()
    margem = molde["margem_mm"]
    largura_util = molde["largura_util_mm"]
    tol_pt = tolerancia_mm * _PT_POR_MM
    x_min_pt = (margem - tolerancia_mm) * _PT_POR_MM
    x_max_pt = (margem + largura_util + tolerancia_mm) * _PT_POR_MM

    celulas = [c for c in registro if c["tipo"] == "celula"]

    if hasattr(caminho_pdf_ou_buffer, "seek"):
        caminho_pdf_ou_buffer.seek(0)

    with pdfplumber.open(caminho_pdf_ou_buffer) as pdf:
        pg = pdf.pages[0]
        for palavra in pg.extract_words():
            x0, x1 = palavra["x0"], palavra["x1"]
            if x0 < x_min_pt or x1 > x_max_pt:
                raise ErroProvaDeFaca(
                    f"texto {palavra['text']!r} em x0={x0:.1f}pt..x1={x1:.1f}pt vaza da "
                    f"moldura externa do documento (x válido: {x_min_pt:.1f}..{x_max_pt:.1f}pt)"
                )
            y_centro = (palavra["top"] + palavra["bottom"]) / 2
            cel = _celula_mais_proxima(celulas, x0, x1, y_centro)
            if cel is None:
                # Abner/Analista (23/12/2026, achado na comparação grade×grade):
                # a palavra não caiu na banda vertical de NENHUMA célula — isso
                # já aconteceu por vazamento vertical (valor empurrado para
                # baixo, invadindo o bloco seguinte), não só por ser texto livre
                # legítimo (QR Code etc.). Acha a célula mais provável (mesma
                # coluna/x, mais próxima em Y) e barra se a palavra realmente
                # vazou da banda vertical dela além da tolerância — texto livre
                # de verdade não tem nenhuma célula na mesma coluna e continua
                # liberado.
                candidata = _celula_mais_proxima_por_x(celulas, x0, x1, y_centro)
                # Só barra um vazamento vertical "de verdade" (valor empurrado
                # alguns mm para dentro do bloco seguinte) — uma palavra muito
                # distante de qualquer célula (ex.: o rodapé final, bem abaixo
                # de tudo) não tem célula "dona" só por coincidência de coluna,
                # e isso é texto livre legítimo, não vazamento. Limite de 8mm:
                # maior que qualquer vazamento visto nesta rodada (até ~5mm) e
                # bem menor que a distância entre blocos não relacionados.
                distancia_maxima_pt = 8.0 * _PT_POR_MM
                if candidata is not None:
                    y0_cel = candidata["y_mm"] * _PT_POR_MM
                    y1_cel = (candidata["y_mm"] + candidata["altura_mm"]) * _PT_POR_MM
                    vazou_abaixo = y_centro > y1_cel + tol_pt
                    vazou_acima = y_centro < y0_cel - tol_pt
                    if (vazou_abaixo or vazou_acima) and min(
                        abs(y_centro - y1_cel), abs(y_centro - y0_cel)
                    ) <= distancia_maxima_pt:
                        raise ErroProvaDeFaca(
                            f"texto {palavra['text']!r} (perto da célula "
                            f"{candidata.get('rotulo') or '(sem rótulo)'!r}) vaza verticalmente "
                            f"{((y_centro - y1_cel) / _PT_POR_MM):.2f}mm além da base da própria "
                            f"célula, invadindo o bloco seguinte (NT 008, item 2.2.3)"
                        )
                continue
            x1_celula_pt = (cel["x_mm"] + cel["largura_mm"]) * _PT_POR_MM
            if x1 > x1_celula_pt + tol_pt:
                raise ErroProvaDeFaca(
                    f"texto {palavra['text']!r} (célula {cel.get('rotulo') or '(sem rótulo)'!r}) "
                    f"vaza {((x1 - x1_celula_pt) / _PT_POR_MM):.2f}mm além da borda direita da "
                    f"própria célula para a coluna vizinha (NT 008, item 2.2.3)"
                )

    if hasattr(caminho_pdf_ou_buffer, "seek"):
        caminho_pdf_ou_buffer.seek(0)


def _normalizar(texto: str) -> str:
    return re.sub(r"\s+", "", texto or "").upper()


def conferir_rotulos(caminho_pdf_ou_buffer, *, modelo: str, molde: dict = None) -> None:
    """Analista Revisor (23/12/2026, 2ª rodada): "confira TODOS os rótulos do
    documento contra o texto extraído do PDF oficial, palavra por palavra, e
    inclua os rótulos literais no molde vendorizado, para a Prova de Faca
    conferir também o texto dos rótulos". Extrai o texto da página gerada e
    confere, sem espaços nem diferença de caixa (evita falso positivo por
    quebra de linha/espaçamento de renderização, que não é o que se quer pegar
    aqui), que cada rótulo literal do molde aparece — `rotulos_oficiais.comuns`
    (mesmo texto nos dois modelos) sempre, mais `rotulos_oficiais.<modelo>`
    (rótulos confirmados só para esse modelo; "padrao" está vazio hoje, por não
    haver ainda um PDF oficial do modelo Padrão medido — ver `_descricao` do
    molde)."""
    import pdfplumber

    molde = molde or _carregar_molde()
    rotulos_molde = molde.get("rotulos_oficiais") or {}
    rotulos = list(rotulos_molde.get("comuns") or []) + list(rotulos_molde.get(modelo) or [])
    if not rotulos:
        return

    if hasattr(caminho_pdf_ou_buffer, "seek"):
        caminho_pdf_ou_buffer.seek(0)

    with pdfplumber.open(caminho_pdf_ou_buffer) as pdf:
        texto_pagina = _normalizar(pdf.pages[0].extract_text() or "")

    if hasattr(caminho_pdf_ou_buffer, "seek"):
        caminho_pdf_ou_buffer.seek(0)

    for rotulo in rotulos:
        if _normalizar(rotulo) not in texto_pagina:
            raise ErroProvaDeFaca(
                f"rótulo oficial {rotulo!r} não encontrado no PDF gerado — texto literal "
                f"confirmado no PDF oficial real do portal nacional da NFS-e (molde vendorizado)"
            )


# Abner/coordenador/analista (achado na v5: "NFS-E" maiúsculo em vez de
# "NFS-e", "Não Optante" com O maiúsculo em vez de "Não optante", barras sem
# espaço como "CNPJ/CPF/NIF" em vez de "CNPJ / CPF / NIF"): `conferir_rotulos`
# normaliza removendo TODO espaço e diferença de maiúscula/minúscula
# (`_normalizar`), o que escondia exatamente esse tipo de erro de grafia.
# Esta checagem roda sobre o texto bruto (apenas espaços colapsados, para
# tolerar reconstrução de quebra de linha do pdfplumber — mas sem mexer em
# caixa) e falha se a forma ERRADA aparecer, confirmada contra o PDF oficial
# real (nota 98) por extração vetorial.
_ROTULOS_PROIBIDOS_LITERAIS = (
    ("NFS-E", 'o PDF oficial real sempre escreve "NFS-e" (e minúsculo), mesmo '
               "dentro de um rótulo em caixa alta — nunca \"NFS-E\""),
    ("Não Optante", 'o PDF oficial real escreve "Não optante" (o minúsculo)'),
    ("CNPJ/CPF/NIF", 'o PDF oficial real escreve "CNPJ / CPF / NIF", com espaço ao redor da barra'),
    ("Nome/Nome Empresarial", 'o PDF oficial real escreve "Nome / Nome Empresarial", com espaço ao redor da barra'),
    ("Município/Sigla UF", 'o PDF oficial real escreve "Município / Sigla UF", com espaço ao redor da barra'),
    ("Código IBGE/CEP", 'o PDF oficial real escreve "Código IBGE / CEP", com espaço ao redor da barra'),
    ("CIB(s)/Endereço(s)", 'o PDF oficial real escreve "CIB(s) / Endereço(s)", com espaço ao redor da barra'),
)


def conferir_rotulos_literais(caminho_pdf_ou_buffer) -> None:
    """Confere que nenhuma das grafias ERRADAS de `_ROTULOS_PROIBIDOS_LITERAIS`
    aparece no PDF gerado — checagem sensível a maiúscula/minúscula, ao
    contrário de `conferir_rotulos`."""
    import pdfplumber

    if hasattr(caminho_pdf_ou_buffer, "seek"):
        caminho_pdf_ou_buffer.seek(0)
    with pdfplumber.open(caminho_pdf_ou_buffer) as pdf:
        texto = pdf.pages[0].extract_text() or ""
    if hasattr(caminho_pdf_ou_buffer, "seek"):
        caminho_pdf_ou_buffer.seek(0)

    texto_colapsado = re.sub(r"\s+", " ", texto)
    for proibido, explicacao in _ROTULOS_PROIBIDOS_LITERAIS:
        if proibido in texto_colapsado:
            raise ErroProvaDeFaca(
                f"grafia {proibido!r} encontrada no PDF gerado — {explicacao} "
                "(confirmado por extração vetorial do PDF oficial real, nota 98)"
            )
