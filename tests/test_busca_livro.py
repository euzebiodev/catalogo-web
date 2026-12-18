"""Testes da busca de livro por foto. Não acessam a internet nem a DeepSeek: as chamadas são substituídas."""

import json
import unittest
from unittest import mock

from app import busca_livro

def _jpeg_valido():
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (10, 20, 30)).save(buffer, format="JPEG")
    return buffer.getvalue()


JPEG_MINIMO = _jpeg_valido()


def resposta_deepseek(conteudo):
    return json.dumps({"choices": [{"message": {"content": conteudo}}]}).encode("utf-8")


class LeituraDasFotosTest(unittest.TestCase):
    def test_sem_chave_levanta_erro_claro(self):
        with self.assertRaises(busca_livro.BuscaIndisponivel) as contexto:
            busca_livro.ler_fotos(None, [JPEG_MINIMO])
        self.assertIn("DEEPSEEK_API_KEY", str(contexto.exception))

    def test_sem_foto_levanta_erro(self):
        with self.assertRaises(busca_livro.BuscaIndisponivel):
            busca_livro.ler_fotos("chave", [])

    def test_le_json_da_deepseek_e_normaliza(self):
        conteudo = json.dumps({
            "titulo": "  Dom Casmurro ",
            "autor": "Machado de Assis",
            "editora": None,
            "ano_publicacao": "1899",
            "paginas": 256,
            "isbn13": "978-85-359-0277-0",
            "isbn10": "",
            "idioma": "Português",
        })
        with mock.patch.object(busca_livro, "_ler", return_value=resposta_deepseek(conteudo)) as ler:
            dados = busca_livro.ler_fotos("chave", [JPEG_MINIMO])

        self.assertEqual(dados["titulo"], "Dom Casmurro")
        self.assertEqual(dados["ano_publicacao"], 1899)
        self.assertEqual(dados["paginas"], 256)
        self.assertEqual(dados["isbn13"], "9788535902770")
        self.assertIsNone(dados["isbn10"])
        self.assertIsNone(dados["editora"])

        pedido = ler.call_args[0][0]
        corpo = json.loads(pedido.data.decode("utf-8"))
        self.assertEqual(corpo["model"], "deepseek-flash")
        self.assertEqual(corpo["response_format"], {"type": "json_object"})
        imagem = corpo["messages"][0]["content"][1]
        self.assertEqual(imagem["type"], "image_url")
        self.assertTrue(imagem["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(pedido.get_header("Authorization"), "Bearer chave")

    def test_json_invalido_da_deepseek_vira_erro_amigavel(self):
        with mock.patch.object(busca_livro, "_ler", return_value=resposta_deepseek("   ")):
            with self.assertRaises(busca_livro.BuscaIndisponivel):
                busca_livro.ler_fotos("chave", [JPEG_MINIMO])

    def test_falha_de_rede_vira_erro_amigavel(self):
        with mock.patch.object(busca_livro, "_ler", side_effect=OSError("sem rede")):
            with self.assertRaises(busca_livro.BuscaIndisponivel):
                busca_livro.ler_fotos("chave", [JPEG_MINIMO])


class FontesTest(unittest.TestCase):
    def test_google_books_monta_candidato(self):
        dados = {
            "items": [{
                "volumeInfo": {
                    "title": "Dom Casmurro",
                    "authors": ["Machado de Assis"],
                    "publisher": "Editora X",
                    "publishedDate": "2008-05-01",
                    "pageCount": 256,
                    "language": "pt",
                    "industryIdentifiers": [
                        {"type": "ISBN_10", "identifier": "8535902775"},
                        {"type": "ISBN_13", "identifier": "9788535902770"},
                    ],
                    "imageLinks": {"thumbnail": "http://books.google.com/capa.jpg"},
                }
            }]
        }
        with mock.patch.object(busca_livro, "_ler", return_value=json.dumps(dados).encode()):
            resultados = busca_livro.buscar_google_books(titulo="Dom Casmurro", autor="Machado")

        self.assertEqual(len(resultados), 1)
        item = resultados[0]
        self.assertEqual(item["fonte"], "Google Books")
        self.assertEqual(item["autores"], "Machado de Assis")
        self.assertEqual(item["ano_publicacao"], 2008)
        self.assertEqual(item["isbn13"], "9788535902770")
        self.assertEqual(item["capa_url"], "https://books.google.com/capa.jpg")

    def test_open_library_monta_capa_pelo_cover_id(self):
        dados = {"docs": [{
            "title": "O Hobbit",
            "author_name": ["J. R. R. Tolkien"],
            "publisher": ["HarperCollins"],
            "first_publish_year": 1937,
            "isbn": ["9788595084742", "8595084742"],
            "cover_i": 12345,
            "key": "/works/OL1W",
        }]}
        with mock.patch.object(busca_livro, "_ler", return_value=json.dumps(dados).encode()):
            resultados = busca_livro.buscar_open_library(titulo="O Hobbit")

        item = resultados[0]
        self.assertEqual(item["isbn13"], "9788595084742")
        self.assertEqual(item["isbn10"], "8595084742")
        self.assertEqual(item["capa_url"], "https://covers.openlibrary.org/b/id/12345-L.jpg")

    def test_fonte_fora_do_ar_nao_derruba_a_busca(self):
        with mock.patch.object(busca_livro, "_ler", side_effect=OSError("fora do ar")):
            self.assertEqual(busca_livro.buscar_google_books(titulo="X"), [])
            self.assertEqual(busca_livro.buscar_open_library(titulo="X"), [])
            self.assertEqual(busca_livro.buscar_amazon(titulo="X"), [])

    def test_amazon_le_resultado_da_busca(self):
        html = (
            '<div data-component-type="s-search-result" data-asin="8535902775">'
            '<img class="s-image" src="https://m.media-amazon.com/images/I/capa.jpg" alt="x">'
            '<h2><a><span>Dom Casmurro</span></a></h2></div>'
        )
        with mock.patch.object(busca_livro, "_ler", return_value=html.encode()):
            resultados = busca_livro.buscar_amazon(titulo="Dom Casmurro")

        self.assertEqual(len(resultados), 1)
        self.assertEqual(resultados[0]["fonte"], "Amazon")
        self.assertEqual(resultados[0]["titulo"], "Dom Casmurro")
        self.assertEqual(resultados[0]["isbn10"], "8535902775")
        self.assertEqual(resultados[0]["capa_url"], "https://m.media-amazon.com/images/I/capa.jpg")

    def test_amazon_le_layout_novo_com_asin_antes_do_marcador(self):
        html = (
            '<div role="listitem" data-asin="8566636767" data-index="2" '
            'data-component-type="s-search-result" class="s-result-item">'
            '<img class="s-image" src="https://m.media-amazon.com/images/I/71+Ge+ysdqL._SY522_.jpg" alt="x">'
            '<h2 class="a-size-mini"><span>De Volta Para o Futuro</span></h2></div>'
            '<div data-asin="" data-component-type="s-search-result"></div>'
        )
        with mock.patch.object(busca_livro, "_ler", return_value=html.encode()):
            resultados = busca_livro.buscar_amazon(titulo="De Volta para o Futuro")

        self.assertEqual([r["isbn10"] for r in resultados], ["8566636767"])
        self.assertEqual(resultados[0]["titulo"], "De Volta Para o Futuro")

    def test_leitura_da_foto_monta_subtitulo_e_marca_capa(self):
        conteudo = json.dumps({
            "titulo": "De Volta para o Futuro",
            "subtitulo": "Os Bastidores da Trilogia",
            "autor": "Caseen Gaines",
            "sinopse": "Os bastidores da trilogia.",
            "capa_eh_foto": True,
        })
        with mock.patch.object(busca_livro, "_ler", return_value=resposta_deepseek(conteudo)):
            dados = busca_livro.ler_fotos("chave", [JPEG_MINIMO])
        self.assertEqual(dados["titulo"], "De Volta para o Futuro: Os Bastidores da Trilogia")
        self.assertEqual(dados["sinopse"], "Os bastidores da trilogia.")
        self.assertTrue(dados["capa_eh_foto"])

    def test_pesquisa_na_web_usa_ferramenta_e_completa_so_os_nulos(self):
        lido = {"titulo": "Dom Casmurro", "autor": "Machado de Assis", "editora": None, "sinopse": "da foto",
                "isbn13": None, "isbn10": None, "paginas": None, "ano_publicacao": None, "idioma": None,
                "capa_eh_foto": True}
        resposta = {"choices": [{"message": {
            "content": 'Achei: {"editora": "Darkside", "sinopse": "da loja", "isbn13": "978-85-359-0277-0", '
                       '"isbn10": null, "paginas": 256, "capa_url": "https://m.media-amazon.com/images/I/x.jpg"}',
            "server_tool_calls": [{"sources": [{"url": "https://www.amazon.com.br/dp/8535902775"}]}],
        }}]}
        with mock.patch.object(busca_livro, "_ler", return_value=json.dumps(resposta).encode()) as ler:
            encontrado, links = busca_livro.pesquisar_na_web("chave", lido)
            corpo = json.loads(ler.call_args[0][0].data.decode("utf-8"))

        self.assertEqual(corpo["tools"], [{"type": "deepseek_web_search"}])
        self.assertEqual(links, ["https://www.amazon.com.br/dp/8535902775"])

        completo = busca_livro.completar_com_pesquisa(lido, encontrado)
        self.assertEqual(completo["editora"], "Darkside")
        self.assertEqual(completo["paginas"], 256)
        self.assertEqual(completo["isbn13"], "9788535902770")
        self.assertEqual(completo["capa_url"], "https://m.media-amazon.com/images/I/x.jpg")
        self.assertEqual(completo["sinopse"], "da foto")  # o que a foto já trouxe fica
        self.assertTrue(completo["capa_eh_foto"])

    def test_capa_de_host_nao_permitido_e_descartada(self):
        # Um endereço fora da lista de capas não pode virar capa: o download seria recusado na hora de gravar.
        completo = busca_livro.completar_com_pesquisa(
            {"titulo": "X"}, {"capa_url": "https://leitura.com.br/capa.jpg"}
        )
        self.assertIsNone(completo.get("capa_url"))

    def test_pesquisa_sem_json_vira_erro_amigavel(self):
        resposta = {"choices": [{"message": {"content": "não achei nada"}}]}
        with mock.patch.object(busca_livro, "_ler", return_value=json.dumps(resposta).encode()):
            with self.assertRaises(busca_livro.BuscaIndisponivel):
                busca_livro.pesquisar_na_web("chave", {"titulo": "X"})

    def test_buscar_fontes_remove_repetidos_pelo_isbn(self):
        mesmo = {"isbn13": "9788535902770", "isbn10": None, "titulo": "A"}
        with mock.patch.object(busca_livro, "buscar_amazon", return_value=[dict(mesmo, fonte="Amazon")]), \
             mock.patch.object(busca_livro, "ler_pagina_amazon", return_value=None), \
             mock.patch.object(busca_livro, "buscar_google_books", return_value=[dict(mesmo, fonte="Google")]), \
             mock.patch.object(busca_livro, "buscar_open_library", return_value=[]):
            resultados = busca_livro.buscar_fontes({"titulo": "A", "isbn13": "9788535902770"})
        self.assertEqual([r["fonte"] for r in resultados], ["Amazon"])


class CapaDaInternetTest(unittest.TestCase):
    def test_recusa_host_que_nao_esta_na_lista(self):
        with self.assertRaises(busca_livro.BuscaIndisponivel):
            busca_livro.baixar_capa("https://exemplo.com/capa.jpg")

    def test_recusa_http_mesmo_em_host_permitido(self):
        with self.assertRaises(busca_livro.BuscaIndisponivel):
            busca_livro.baixar_capa("http://books.google.com/capa.jpg")

    def test_aceita_imagem_valida_de_host_permitido(self):
        abridor = mock.MagicMock()
        abridor.open.return_value.__enter__.return_value.read.return_value = JPEG_MINIMO
        with mock.patch.object(busca_livro.urllib.request, "build_opener", return_value=abridor):
            dados = busca_livro.baixar_capa("https://covers.openlibrary.org/b/id/1-L.jpg")
        self.assertEqual(dados[:3], b"\xff\xd8\xff")  # JPEG: entrou sem mudança

    def test_recusa_resposta_que_nao_e_imagem(self):
        abridor = mock.MagicMock()
        abridor.open.return_value.__enter__.return_value.read.return_value = b"<html>captcha</html>"
        with mock.patch.object(busca_livro.urllib.request, "build_opener", return_value=abridor):
            with self.assertRaises(busca_livro.BuscaIndisponivel):
                busca_livro.baixar_capa("https://m.media-amazon.com/images/I/capa.jpg")


class UtilitariosTest(unittest.TestCase):
    def test_isbn_so_com_digitos(self):
        self.assertEqual(busca_livro._so_digitos("85-359-0277-5"), "8535902775")
        self.assertIsNone(busca_livro._so_digitos(None))

    def test_ano_fora_da_faixa_vira_none(self):
        self.assertEqual(busca_livro._inteiro_ou_none("1899"), 1899)
        self.assertIsNone(busca_livro._inteiro_ou_none("9999"))
        self.assertIsNone(busca_livro._inteiro_ou_none(None))


if __name__ == "__main__":
    unittest.main()
