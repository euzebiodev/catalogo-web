"""Identificação de livros a partir de fotos e busca de dados e capas na internet.

- DeepSeek (modelo deepseek-flash, com entrada de imagem) lê as fotos e devolve os dados em JSON.
- As fontes são consultadas com esses dados: Amazon (busca e página do ISBN), Google Books e Open Library.
- A capa escolhida é baixada só de hosts conhecidos, e só se for JPG, PNG ou WEBP.

Tudo usa urllib da biblioteca padrão. Sem chave da DeepSeek, a busca por foto fica desligada.
"""

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from html import unescape

from . import edicao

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

PROMPT_LEITURA = (
    "Você recebe fotos de um livro (capa, contracapa, lombada ou ficha catalográfica). "
    "Responda somente um objeto JSON com estas chaves: titulo, autor, editora, ano_publicacao, "
    "paginas, isbn13, isbn10, idioma. Use null quando a informação não aparecer na foto. "
    "Não invente dados. ano_publicacao e paginas são números inteiros. "
    "idioma é o nome do idioma em português, como 'Português' ou 'Inglês'."
)


def _data_url(dados):
    tipo = edicao.tipo_da_imagem(dados)
    mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[tipo]
    return f"data:{mime};base64,{base64.b64encode(dados).decode('ascii')}"


def ler_fotos(chave_api, fotos):
    """Manda as fotos para a DeepSeek e devolve o dicionário com os dados lidos."""
    if not chave_api:
        raise BuscaIndisponivel("A busca por foto não está configurada (falta DEEPSEEK_API_KEY).")
    if not fotos:
        raise BuscaIndisponivel("Envie pelo menos uma foto.")

    conteudo = [{"type": "text", "text": PROMPT_LEITURA + " Responda em JSON."}]
    for dados in fotos:
        conteudo.append({"type": "image_url", "image_url": {"url": _data_url(dados), "detail": "high"}})

    corpo = {
        "model": DEEPSEEK_MODELO,
        "messages": [{"role": "user", "content": conteudo}],
        "response_format": {"type": "json_object"},
        "max_tokens": 800,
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

    return {
        "titulo": _texto_ou_none(dados.get("titulo")),
        "autor": _texto_ou_none(dados.get("autor")),
        "editora": _texto_ou_none(dados.get("editora")),
        "ano_publicacao": _inteiro_ou_none(dados.get("ano_publicacao")),
        "paginas": _inteiro_ou_none(dados.get("paginas")),
        "isbn13": _so_digitos(_texto_ou_none(dados.get("isbn13"))),
        "isbn10": _so_digitos(_texto_ou_none(dados.get("isbn10"))),
        "idioma": _texto_ou_none(dados.get("idioma")),
    }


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
    url = "https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(
        {"q": consulta, "maxResults": 5, "printType": "books"}
    )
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
            link=info.get("infoLink"),
        ))
    return resultados


def buscar_open_library(titulo=None, autor=None, isbn=None):
    parametros = {"limit": 5}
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

    resultados = []
    for bloco in re.split(r'data-component-type="s-search-result"', html)[1:6]:
        asin = re.search(r'data-asin="([A-Z0-9]{10})"', bloco)
        titulo_bloco = re.search(r'<h2[^>]*>.*?<span[^>]*>(.*?)</span>', bloco, re.S)
        imagem = re.search(r'<img[^>]+class="s-image"[^>]+src="([^"]+)"', bloco)
        if not (asin and titulo_bloco):
            continue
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
    return resultados


def buscar_fontes(dados):
    """Consulta as fontes com os dados lidos da foto e junta os resultados sem repetir o mesmo livro."""
    titulo = dados.get("titulo")
    autor = dados.get("autor")
    isbn = dados.get("isbn13") or dados.get("isbn10")

    encontrados = []
    for consulta in (buscar_amazon, buscar_google_books, buscar_open_library):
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
    """Baixa a capa de um host permitido. Devolve os bytes se for JPG, PNG ou WEBP; senão levanta BuscaIndisponivel."""
    _checar_url_de_capa(url)
    abridor = urllib.request.build_opener(_RedirecionamentoSeguro)
    try:
        with abridor.open(_pedido(url), timeout=TEMPO_LIMITE) as resposta:
            dados = resposta.read(MAX_CAPA_BAIXADA + 1)
    except (urllib.error.URLError, OSError) as falha:
        raise BuscaIndisponivel(f"Não consegui baixar a capa: {falha}") from falha
    if len(dados) > MAX_CAPA_BAIXADA:
        raise BuscaIndisponivel("A capa baixada é grande demais.")
    if edicao.tipo_da_imagem(dados) is None:
        raise BuscaIndisponivel("A capa da internet não é uma imagem JPG, PNG ou WEBP.")
    return dados
