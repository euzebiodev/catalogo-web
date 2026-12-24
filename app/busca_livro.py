"""Identificação de livros a partir de fotos e busca de dados e capas na internet.

- DeepSeek (modelo deepseek-flash, com entrada de imagem) lê as fotos e devolve os dados em JSON.
- As fontes são consultadas com esses dados: Amazon (busca e página do ISBN), Google Books e Open Library.
- A capa escolhida é baixada só de hosts conhecidos. Qualquer formato de imagem é aceito e convertido.

Tudo usa urllib da biblioteca padrão. Sem chave da DeepSeek, a busca por foto fica desligada.
"""

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from html import unescape

from . import edicao, imagem

DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODELO = "deepseek-flash"
TEMPO_LIMITE = 60
USER_AGENT = "catalogo-web/1.0 (uso pessoal)"
MAX_FOTOS = 4
MAX_CAPA_BAIXADA = 30 * 1024 * 1024

# Só baixamos capas desses hosts (HTTPS). Evita que o servidor busque URLs arbitrárias.
HOSTS_DE_CAPA = (
    "m.media-amazon.com",
    "images-na.ssl-images-amazon.com",
    "images-eu.ssl-images-amazon.com",
    "books.google.com",
    "books.googleusercontent.com",
    "covers.openlibrary.org",
    # Discogs (vinis): imagens das releases.
    "i.discogs.com",
    "img.discogs.com",
    # Mercado Livre (gibis e álbuns): fotos de anúncios e de produtos.
    "http2.mlstatic.com",
    # Panini Brasil (gibis e álbuns): fotos de produtos em /media/catalog/product/.
    "panini.com.br",
)


class BuscaIndisponivel(Exception):
    """A busca não pode ser feita (sem chave, DeepSeek fora do ar etc.). A mensagem vai para o usuário."""


def _pedido(url, corpo=None, cabecalhos=None):
    cabecalhos = {"User-Agent": USER_AGENT, **(cabecalhos or {})}
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo).encode("utf-8")
        cabecalhos["Content-Type"] = "application/json"
    return urllib.request.Request(url, data=dados, headers=cabecalhos)


def _ler(pedido):
    with urllib.request.urlopen(pedido, timeout=TEMPO_LIMITE) as resposta:
        return resposta.read()


def _texto_ou_none(valor):
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def _inteiro_ou_none(valor):
    try:
        numero = int(str(valor).strip()[:4] if valor is not None else "")
    except ValueError:
        return None
    return numero if 0 < numero <= 2100 else None


def _so_digitos(valor):
    return re.sub(r"[^0-9Xx]", "", valor or "").upper() or None


# ---------- DeepSeek: leitura das fotos ----------

# Por tipo de item: o que ler na foto, o que pesquisar na web, como o item é citado no texto
# e quais campos do formulário recebem cada chave do JSON (formulário -> chave do JSON).
CHAVES_INTEIRAS = {
    "ano_publicacao", "paginas", "numero_serie", "numero_edicao",
    "numero_musicas", "numero_figurinhas", "copa_ano",
}
CHAVES_SIM_NAO = {"capa_eh_foto", "serie"}
CHAVES_ISBN = {"isbn10", "isbn13"}

ESPECIFICACOES = {
    "livros": {
        "item": "este livro",
        "descricao": "um livro (capa, contracapa, lombada ou ficha catalográfica)",
        "leitura": ["titulo", "subtitulo", "autor", "editora", "ano_publicacao", "paginas",
                    "isbn13", "isbn10", "idioma", "sinopse", "capa_eh_foto"],
        "pesquisa": ["titulo", "autor", "editora", "ano_publicacao", "paginas", "isbn13",
                     "isbn10", "idioma", "sinopse", "capa_url"],
        "pedido": ["titulo", "autor", "editora", "isbn13", "isbn10"],
        "completar": ["autor", "editora", "ano_publicacao", "paginas", "idioma", "sinopse", "capa_url"],
        "formulario": {"titulo": "titulo", "autores": "autor", "editora": "editora",
                       "ano_publicacao": "ano_publicacao", "paginas": "paginas", "isbn10": "isbn10",
                       "isbn13": "isbn13", "lingua": "idioma", "sinopse": "sinopse"},
    },
    "gibis": {
        "item": "este gibi",
        "descricao": "uma revista em quadrinhos ou gibi (capa, contracapa ou ficha técnica)",
        "fontes": "Procure primeiro na Amazon Brasil (amazon.com.br) e depois na Panini Brasil e no Mercado Livre.",
        "leitura": ["titulo", "editora", "ano_publicacao", "paginas", "isbn13", "isbn10",
                    "nome_serie", "numero_serie", "numero_edicao", "sinopse", "capa_eh_foto"],
        "pesquisa": ["titulo", "editora", "ano_publicacao", "paginas", "isbn13", "isbn10",
                     "nome_serie", "numero_serie", "numero_edicao", "sinopse", "capa_url"],
        "pedido": ["titulo", "editora", "nome_serie", "numero_edicao", "isbn13", "isbn10"],
        "completar": ["editora", "ano_publicacao", "paginas", "nome_serie", "numero_serie",
                      "numero_edicao", "sinopse", "capa_url"],
        "formulario": {"titulo": "titulo", "editora": "editora", "ano_publicacao": "ano_publicacao",
                       "paginas": "paginas", "isbn10": "isbn10", "isbn13": "isbn13", "sinopse": "sinopse",
                       "serie": "serie", "nome_serie": "nome_serie", "numero_serie": "numero_serie",
                       "numero_edicao": "numero_edicao"},
    },
    "vinil": {
        "item": "este disco de vinil",
        "descricao": "um disco de vinil (capa, contracapa ou etiqueta do disco)",
        "fontes": "Procure primeiro no Discogs e depois na Amazon Brasil (amazon.com.br).",
        "leitura": ["titulo", "artista", "gravadora", "ano_publicacao", "numero_catalogo",
                    "numero_musicas", "capa_eh_foto"],
        "pesquisa": ["titulo", "artista", "gravadora", "ano_publicacao", "numero_catalogo",
                     "numero_musicas", "capa_url"],
        "pedido": ["titulo", "artista", "gravadora", "numero_catalogo"],
        "completar": ["gravadora", "ano_publicacao", "numero_catalogo", "numero_musicas", "capa_url"],
        "formulario": {"titulo": "titulo", "artistas": "artista", "gravadora": "gravadora",
                       "ano_publicacao": "ano_publicacao", "numero_catalogo": "numero_catalogo",
                       "numero_musicas": "numero_musicas"},
    },
    "album": {
        "item": "este álbum de figurinhas",
        "descricao": "um álbum de figurinhas (capa ou páginas)",
        "fontes": "Procure primeiro no site da Panini Brasil e depois na Amazon Brasil (amazon.com.br) e no Mercado Livre.",
        "leitura": ["titulo", "editora", "ano_publicacao", "numero_figurinhas", "copa_ano", "capa_eh_foto"],
        "pesquisa": ["titulo", "editora", "ano_publicacao", "numero_figurinhas", "copa_ano", "capa_url"],
        "pedido": ["titulo", "editora", "ano_publicacao", "copa_ano"],
        "completar": ["editora", "ano_publicacao", "numero_figurinhas", "copa_ano", "capa_url"],
        "formulario": {"titulo": "titulo", "editora": "editora", "ano_publicacao": "ano_publicacao",
                       "numero_figurinhas": "numero_figurinhas", "copa_ano": "copa_ano"},
    },
}


def _prompt_leitura(tipo):
    especificacao = ESPECIFICACOES[tipo]
    chaves = ", ".join(especificacao["leitura"])
    return (
        f"Você recebe fotos de {especificacao['descricao']}. "
        f"Responda somente um objeto JSON com estas chaves: {chaves}. "
        "Leia o que aparece nas fotos. Se você reconhecer o item com segurança, complete os campos "
        "que faltam com o que sabe sobre ele. Use null quando não souber, e nunca invente número ou ISBN. "
        "capa_eh_foto é true se uma das fotos mostra a capa frontal, para usar a foto como capa; "
        "false se for só lombada, contracapa ou ficha. "
        "Ano, páginas, números e copa_ano são inteiros. sinopse é um resumo curto em português. "
        "idioma é o nome do idioma em português, como 'Português' ou 'Inglês'."
    )


PROMPT_LEITURA = _prompt_leitura("livros")


def _data_url(dados):
    tipo = edicao.tipo_da_imagem(dados)
    mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[tipo]
    return f"data:{mime};base64,{base64.b64encode(dados).decode('ascii')}"


def _limpar(chave, valor):
    if chave in CHAVES_SIM_NAO:
        return valor is True
    if chave in CHAVES_INTEIRAS:
        return _inteiro_ou_none(valor)
    if chave in CHAVES_ISBN:
        return _so_digitos(_texto_ou_none(valor))
    return _texto_ou_none(valor)


def _derivados(tipo, dados):
    """Campos que vêm de outros: o gibi fica marcado como série quando a leitura trouxe o nome da série."""
    if "serie" in ESPECIFICACOES[tipo]["formulario"]:
        dados["serie"] = True if dados.get("nome_serie") else None
    return dados


def _normalizar(tipo, dados, chaves):
    """Limpa o JSON da leitura: junta título e subtítulo e converte cada campo para o tipo certo."""
    resultado = {}
    for chave in chaves:
        if chave == "subtitulo":
            continue
        if chave == "titulo":
            titulo = _texto_ou_none(dados.get("titulo"))
            subtitulo = _texto_ou_none(dados.get("subtitulo"))
            resultado[chave] = f"{titulo}: {subtitulo}" if titulo and subtitulo else titulo
        else:
            resultado[chave] = _limpar(chave, dados.get(chave))
    return _derivados(tipo, resultado)


def ler_fotos(chave_api, fotos, tipo="livros"):
    """Manda as fotos para a DeepSeek e devolve o dicionário com os dados lidos do item (do tipo indicado)."""
    if not chave_api:
        raise BuscaIndisponivel("A busca por foto não está configurada (falta DEEPSEEK_API_KEY).")
    if not fotos:
        raise BuscaIndisponivel("Envie pelo menos uma foto.")

    conteudo = [{"type": "text", "text": _prompt_leitura(tipo) + " Responda em JSON."}]
    for dados in fotos:
        conteudo.append({"type": "image_url", "image_url": {"url": _data_url(dados), "detail": "high"}})

    corpo = {
        "model": DEEPSEEK_MODELO,
        "messages": [{"role": "user", "content": conteudo}],
        "response_format": {"type": "json_object"},
        "max_tokens": 6000,  # o modelo raciocina antes de responder; 1500 zerava o texto
        "temperature": 0,
    }
    pedido = _pedido(DEEPSEEK_URL, corpo, {"Authorization": f"Bearer {chave_api}"})
    try:
        resposta = json.loads(_ler(pedido))
    except (urllib.error.URLError, TimeoutError, OSError) as falha:
        raise BuscaIndisponivel(f"Não consegui falar com a DeepSeek: {falha}") from falha
    except json.JSONDecodeError as falha:
        raise BuscaIndisponivel("A DeepSeek devolveu uma resposta inválida.") from falha

    texto = (resposta.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as falha:
        # A API troca JSON inválido por espaços; tratamos como leitura vazia.
        raise BuscaIndisponivel("Não consegui ler os dados da foto. Tente outra foto, mais nítida.") from falha

    return _normalizar(tipo, dados, ESPECIFICACOES[tipo]["leitura"])


# ---------- DeepSeek: pesquisa na web para completar os dados ----------

PESQUISA_MODELO = "deepseek-flash"
INSTRUCAO_PESQUISA = (
    "Você pesquisa dados de livros na internet, usando a busca na web. "
    "Procure primeiro na Amazon Brasil (amazon.com.br) e depois em outras lojas e bibliotecas. "
    "Responda somente um objeto JSON com estas chaves: titulo, autor, editora, ano_publicacao, "
    "paginas, isbn13, isbn10, idioma, sinopse, capa_url. "
    "Use null quando não encontrar. Não invente. ano_publicacao e paginas são números inteiros. "
    "capa_url é o endereço da imagem da capa, só se você encontrar esse endereço."
)


def _json_da_resposta(texto):
    """Pega o objeto JSON do texto da resposta (a busca pode colocar texto antes ou depois)."""
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio < 0 or fim < inicio:
        raise BuscaIndisponivel("A pesquisa não devolveu um JSON.")
    try:
        return json.loads(texto[inicio:fim + 1])
    except json.JSONDecodeError as falha:
        raise BuscaIndisponivel("A pesquisa devolveu um JSON inválido.") from falha


def _juntar_links(valor, links):
    """Coleta os endereços http(s) de páginas de um trecho de JSON, em qualquer profundidade.

    Ignora os ícones de sites (cdn.deepseek.com) e tira o fragmento (#...) para não repetir a mesma página.
    """
    if isinstance(valor, dict):
        for item in valor.values():
            _juntar_links(item, links)
    elif isinstance(valor, list):
        for item in valor:
            _juntar_links(item, links)
    elif isinstance(valor, str) and valor.startswith(("http://", "https://")):
        url = valor.split("#", 1)[0]
        if urllib.parse.urlparse(url).hostname == "cdn.deepseek.com" or url in links:
            return
        links.append(url)


def _instrucao_pesquisa(tipo):
    if tipo == "livros":
        return INSTRUCAO_PESQUISA
    especificacao = ESPECIFICACOES[tipo]
    return (
        f"Você pesquisa dados de {especificacao['descricao']} na internet, usando a busca na web. "
        f"{especificacao['fontes']} "
        "Responda somente um objeto JSON com estas chaves: "
        f"{', '.join(especificacao['pesquisa'])}. "
        "Use null quando não encontrar. Não invente. Números são inteiros. "
        "capa_url é o endereço da imagem da capa, só se você encontrar esse endereço."
    )


def pesquisar_na_web(chave_api, lido, tipo="livros"):
    """Pede à DeepSeek, com a busca na web ligada, os dados do item. Devolve (dados, links consultados)."""
    if not chave_api:
        raise BuscaIndisponivel("A busca por foto não está configurada (falta DEEPSEEK_API_KEY).")
    especificacao = ESPECIFICACOES[tipo]
    pedido_item = {k: lido.get(k) for k in especificacao["pedido"]}
    corpo = {
        "model": PESQUISA_MODELO,
        "tools": [{"type": "deepseek_web_search"}],
        "thinking": {"type": "disabled"},
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _instrucao_pesquisa(tipo)},
            {
                "role": "user",
                "content": (
                    f"Pesquise {especificacao['item']}: " + json.dumps(pedido_item, ensure_ascii=False)
                    + ". Complete os campos que estão null."
                ),
            },
        ],
    }
    pedido = _pedido(DEEPSEEK_URL, corpo, {"Authorization": f"Bearer {chave_api}"})
    try:
        resposta = json.loads(_ler(pedido))
    except urllib.error.HTTPError as falha:
        raise BuscaIndisponivel(f"A DeepSeek recusou a pesquisa (erro {falha.code}).") from falha
    except (urllib.error.URLError, OSError) as falha:
        raise BuscaIndisponivel(f"Não consegui falar com a DeepSeek na pesquisa: {falha}") from falha
    except json.JSONDecodeError as falha:
        raise BuscaIndisponivel("A DeepSeek devolveu uma resposta inválida na pesquisa.") from falha

    mensagem = (resposta.get("choices") or [{}])[0].get("message") or {}
    encontrado = _json_da_resposta(mensagem.get("content") or "")
    links = []
    _juntar_links({k: v for k, v in mensagem.items() if k != "content"}, links)
    return encontrado, links


def _capa_permitida(url):
    """True se o endereço é HTTPS de um host de capa conhecido."""
    if not isinstance(url, str):
        return False
    partes = urllib.parse.urlparse(url)
    return partes.scheme == "https" and partes.hostname in HOSTS_DE_CAPA


def _isbn_valido(valor, tamanho):
    numero = _so_digitos(valor)
    return numero if numero and len(numero) == tamanho else None


def completar_com_pesquisa(lido, encontrado, tipo="livros"):
    """Preenche com a pesquisa os campos que a leitura da foto deixou null. O que a foto já trouxe fica."""
    especificacao = ESPECIFICACOES[tipo]
    completo = dict(lido)
    for campo in especificacao["completar"]:
        valor = encontrado.get(campo)
        if campo == "capa_url" and not _capa_permitida(valor):
            # A DeepSeek pode devolver um endereço de site que não é de capa. Só usamos os hosts permitidos.
            continue
        if completo.get(campo) is None and valor not in (None, ""):
            completo[campo] = valor
    for campo, tamanho in (("isbn13", 13), ("isbn10", 10)):
        if campo in especificacao["leitura"] and completo.get(campo) is None:
            completo[campo] = _isbn_valido(encontrado.get(campo), tamanho)
    return _derivados(tipo, completo)


# ---------- Fontes ----------

def _candidato(fonte, **campos):
    base = {
        "fonte": fonte,
        "titulo": None,
        "autores": None,
        "editora": None,
        "ano_publicacao": None,
        "paginas": None,
        "isbn10": None,
        "isbn13": None,
        "idioma": None,
        "capa_url": None,
        "sinopse": None,
        "link": None,
    }
    base.update(campos)
    return base


def buscar_google_books(titulo=None, autor=None, isbn=None):
    if isbn:
        consulta = f"isbn:{isbn}"
    else:
        partes = []
        if titulo:
            partes.append(f"intitle:{titulo}")
        if autor:
            partes.append(f"inauthor:{autor}")
        consulta = "+".join(partes)
    if not consulta:
        return []
    parametros = {"q": consulta, "maxResults": 5, "printType": "books"}
    chave = os.environ.get("GOOGLE_BOOKS_API_KEY")
    if chave:
        parametros["key"] = chave  # sem chave, a API usa uma cota compartilhada e costuma dar erro 429
    url = "https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(parametros)
    try:
        dados = json.loads(_ler(_pedido(url)))
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return []

    resultados = []
    for item in dados.get("items", []):
        info = item.get("volumeInfo", {})
        ids = {i.get("type"): i.get("identifier") for i in info.get("industryIdentifiers", [])}
        imagens = info.get("imageLinks", {})
        capa = imagens.get("extraLarge") or imagens.get("large") or imagens.get("thumbnail")
        resultados.append(_candidato(
            "Google Books",
            titulo=_texto_ou_none(info.get("title")),
            autores=", ".join(info.get("authors", [])) or None,
            editora=_texto_ou_none(info.get("publisher")),
            ano_publicacao=_inteiro_ou_none((info.get("publishedDate") or "")[:4]),
            paginas=info.get("pageCount") or None,
            isbn10=ids.get("ISBN_10"),
            isbn13=ids.get("ISBN_13"),
            idioma=_texto_ou_none(info.get("language")),
            capa_url=capa.replace("http://", "https://") if capa else None,
            sinopse=_texto_ou_none(info.get("description")),
            link=info.get("infoLink"),
        ))
    return resultados


def buscar_open_library(titulo=None, autor=None, isbn=None):
    parametros = {
        "limit": 5,
        "fields": "key,title,author_name,publisher,first_publish_year,isbn,cover_i,number_of_pages_median",
    }
    if isbn:
        parametros["isbn"] = isbn
    else:
        if not titulo:
            return []
        parametros["title"] = titulo
        if autor:
            parametros["author"] = autor
    url = "https://openlibrary.org/search.json?" + urllib.parse.urlencode(parametros)
    try:
        dados = json.loads(_ler(_pedido(url)))
    except (urllib.error.URLError, OSError, json.JSONDecodeError):
        return []

    resultados = []
    for doc in dados.get("docs", []):
        isbns = doc.get("isbn") or []
        isbn13 = next((i for i in isbns if len(i) == 13), None)
        isbn10 = next((i for i in isbns if len(i) == 10), None)
        capa = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg" if doc.get("cover_i") else None
        resultados.append(_candidato(
            "Open Library",
            titulo=_texto_ou_none(doc.get("title")),
            autores=", ".join(doc.get("author_name", [])) or None,
            editora=_texto_ou_none((doc.get("publisher") or [None])[0]),
            ano_publicacao=_inteiro_ou_none(doc.get("first_publish_year")),
            paginas=doc.get("number_of_pages_median"),
            isbn10=isbn10,
            isbn13=isbn13,
            idioma=None,
            capa_url=capa,
            link=f"https://openlibrary.org{doc['key']}" if doc.get("key") else None,
        ))
    return resultados


def buscar_amazon(titulo=None, autor=None, isbn=None):
    """Busca na Amazon Brasil, na seção de livros, e lê o primeiro resultado.

    Página HTML sem API: o layout pode mudar e a Amazon pode recusar o acesso (captcha, 503).
    Nesses casos a função devolve lista vazia e as outras fontes continuam valendo.
    """
    termo = isbn or " ".join(parte for parte in (titulo, autor) if parte)
    if not termo:
        return []
    url = "https://www.amazon.com.br/s?" + urllib.parse.urlencode({"k": termo, "i": "stripbooks"})
    try:
        html = _ler(_pedido(url)).decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError):
        return []

    # O layout da Amazon muda com frequência: cada resultado começa no atributo data-asin,
    # e o título (h2) e a imagem (s-image) vêm depois dele, até o próximo resultado.
    resultados = []
    vistos = set()
    for bloco in re.split(r'data-asin="', html)[1:12]:
        asin = re.match(r'([A-Z0-9]{10})"', bloco)
        titulo_bloco = re.search(r'<h2[^>]*>(.*?)</h2>', bloco, re.S)
        if not (asin and titulo_bloco) or asin.group(1) in vistos:
            continue
        vistos.add(asin.group(1))
        imagem = re.search(r'<img[^>]+class="s-image"[^>]+src="([^"]+)"', bloco)
        capa = imagem.group(1) if imagem else None
        if capa and urllib.parse.urlparse(capa).hostname not in HOSTS_DE_CAPA:
            capa = None
        isbn10 = asin.group(1) if re.fullmatch(r"\d{9}[\dX]", asin.group(1)) else None
        resultados.append(_candidato(
            "Amazon",
            titulo=_texto_ou_none(unescape(re.sub(r"<[^>]+>", "", titulo_bloco.group(1)))),
            isbn10=isbn10,
            capa_url=capa,
            link=f"https://www.amazon.com.br/dp/{asin.group(1)}",
        ))
        if len(resultados) >= 5:
            break
    return resultados


def isbn13_de(isbn10):
    """Converte ISBN-10 em ISBN-13 (prefixo 978 e dígito verificador novo)."""
    if not isbn10 or len(isbn10) != 10 or not isbn10[:9].isdigit():
        return None
    base = "978" + isbn10[:9]
    soma = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(base))
    return base + str((10 - soma % 10) % 10)


def isbn10_de(isbn13):
    """Converte ISBN-13 começando em 978 em ISBN-10 (sem o prefixo 978, com dígito verificador novo)."""
    if not isbn13 or len(isbn13) != 13 or not isbn13.isdigit() or not isbn13.startswith("978"):
        return None
    base = isbn13[3:12]
    soma = sum((10 - i) * int(d) for i, d in enumerate(base))
    resto = (11 - soma % 11) % 11
    return base + ("X" if resto == 10 else str(resto))


def _texto_html(trecho):
    sem_tags = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", trecho, flags=re.S)
    return re.sub(r"\s+", " ", unescape(sem_tags)).strip()


def _maior_imagem(json_html):
    """Escolhe a maior imagem do atributo data-a-dynamic-image da Amazon (mapa URL -> [largura, altura])."""
    try:
        mapa = json.loads(unescape(json_html))
    except (json.JSONDecodeError, TypeError):
        return None
    if not mapa:
        return None
    url = max(mapa, key=lambda u: mapa[u][0] * mapa[u][1])
    return url if urllib.parse.urlparse(url).hostname in HOSTS_DE_CAPA else None


def ler_pagina_amazon(isbn10):
    """Lê a página do livro na Amazon Brasil (ASIN = ISBN-10): título, autores, sinopse, ISBN, editora, páginas, capa."""
    if not isbn10:
        return None
    try:
        html = _ler(_pedido(f"https://www.amazon.com.br/dp/{isbn10}")).decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError):
        return None

    titulo = re.search(r'id="productTitle"[^>]*>(.*?)</span>', html, re.S)
    if not titulo:
        return None  # página bloqueada ou sem o produto

    autores = []
    bloco_autores = re.search(r'class="author notFaded"[^>]*>(.*?)(?:</span>\s*</span>|</div>)', html, re.S)
    if bloco_autores:
        texto = _texto_html(bloco_autores.group(1))
        autores = [nome.strip() for nome, papel in re.findall(r"([^,()]+?)\s*\((Autor|Autora|Autores)\)", texto)]

    descricao = re.search(r'id="bookDescription_feature_div".*?<div[^>]*>(.*?)</div>\s*</div>', html, re.S)
    sinopse = _texto_html(descricao.group(1))[:2000] if descricao else None

    imagem = re.search(r'id="landingImage"[^>]*data-a-dynamic-image="([^"]+)"', html)
    capa = _maior_imagem(imagem.group(1)) if imagem else None

    detalhes = _texto_html(html)
    isbn13 = re.search(r"ISBN-13\s*(97[89][0-9-]{10,14})", detalhes)
    isbn10_lido = re.search(r"ISBN-10\s*([0-9]{9}[0-9X])\b", detalhes)
    editora = re.search(r"Editora\s+([^\d|•·]{2,80}?)\s{0,1}(?=\s[A-Z][a-z]+\s|$|Idioma|Número|Dimensões|ISBN)", detalhes)
    paginas = re.search(r"Número de páginas\s+(\d{1,5})", detalhes)
    idioma = re.search(r"Idioma\s+([A-Za-zÀ-ÿ]+)", detalhes)

    isbn10_final = isbn10_lido.group(1) if isbn10_lido else isbn10
    isbn13_final = _so_digitos(isbn13.group(1)) if isbn13 else isbn13_de(isbn10_final)
    return _candidato(
        "Amazon",
        titulo=_texto_ou_none(_texto_html(titulo.group(1))),
        autores=", ".join(autores) or None,
        editora=_texto_ou_none(editora.group(1)) if editora else None,
        paginas=int(paginas.group(1)) if paginas else None,
        isbn10=isbn10_final,
        isbn13=isbn13_final,
        idioma=_texto_ou_none(idioma.group(1)) if idioma else None,
        capa_url=capa,
        sinopse=sinopse,
        link=f"https://www.amazon.com.br/dp/{isbn10}",
    )


def buscar_fontes(dados):
    """Consulta as fontes com os dados lidos da foto e junta os resultados sem repetir o mesmo livro.

    A página da Amazon é a fonte mais completa (sinopse, ISBN-13, editora, páginas, capa em alta),
    então ela vem primeiro. Ela é aberta pelo ISBN-10 (ou pelo ISBN-13 convertido), e os
    primeiros resultados da busca por título também são abertos.
    """
    titulo = dados.get("titulo")
    autor = dados.get("autor")
    isbn = dados.get("isbn13") or dados.get("isbn10")

    encontrados = []
    detalhados = []
    isbn10 = dados.get("isbn10") or isbn10_de(dados.get("isbn13") or "")
    buscas_amazon = buscar_amazon(titulo=titulo, autor=autor, isbn=isbn)
    alvos = ([isbn10] if isbn10 else []) + [c["isbn10"] for c in buscas_amazon if c.get("isbn10")]
    for alvo in dict.fromkeys(alvos).keys():
        if len(detalhados) >= 2:
            break
        pagina = ler_pagina_amazon(alvo)
        if pagina:
            detalhados.append(pagina)
    encontrados.extend(detalhados)
    encontrados.extend(buscas_amazon)
    for consulta in (buscar_google_books, buscar_open_library):
        encontrados.extend(consulta(titulo=titulo, autor=autor, isbn=isbn))

    vistos = set()
    unicos = []
    for candidato in encontrados:
        chave = candidato["isbn13"] or candidato["isbn10"] or (candidato["titulo"] or "").lower()
        if chave and chave in vistos:
            continue
        if chave:
            vistos.add(chave)
        unicos.append(candidato)
    return unicos


# ---------- Capa da internet ----------

class _RedirecionamentoSeguro(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _checar_url_de_capa(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _checar_url_de_capa(url):
    partes = urllib.parse.urlparse(url)
    if partes.scheme != "https" or partes.hostname not in HOSTS_DE_CAPA:
        raise BuscaIndisponivel("Endereço de capa não permitido.")


def baixar_capa(url):
    """Baixa a capa de um host permitido e devolve os bytes em JPG, PNG ou WEBP. Levanta BuscaIndisponivel se não for imagem."""
    _checar_url_de_capa(url)
    abridor = urllib.request.build_opener(_RedirecionamentoSeguro)
    try:
        with abridor.open(_pedido(url), timeout=TEMPO_LIMITE) as resposta:
            dados = resposta.read(MAX_CAPA_BAIXADA + 1)
    except (urllib.error.URLError, OSError) as falha:
        raise BuscaIndisponivel(f"Não consegui baixar a capa: {falha}") from falha
    if len(dados) > MAX_CAPA_BAIXADA:
        raise BuscaIndisponivel("A capa baixada é grande demais.")
    try:
        dados, _ = imagem.normalizar(dados)
    except ValueError as falha:
        raise BuscaIndisponivel("A capa da internet não é uma imagem válida.") from falha
    return dados
