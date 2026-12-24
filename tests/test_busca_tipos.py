"""Testes da busca por foto para gibis, vinis e álbuns. Não acessam a internet nem a DeepSeek."""

import json
import unittest
from unittest import mock

from app import busca_livro, edicao

from tests.test_busca_livro import JPEG_MINIMO, resposta_deepseek


def _corpo(pedido):
    return json.loads(pedido.data.decode("utf-8"))


class MapaDoFormularioTest(unittest.TestCase):
    def test_cada_campo_do_mapa_existe_no_formulario_do_tipo(self):
        for tipo, especificacao in busca_livro.ESPECIFICACOES.items():
            nomes_do_formulario = {c.chave for c in edicao.CAMPOS[tipo]["campos"]}
            for campo_form in especificacao["formulario"]:
                with self.subTest(tipo=tipo, campo=campo_form):
                    self.assertIn(campo_form, nomes_do_formulario)

    def test_todos_os_tipos_tem_especificacao(self):
        self.assertEqual(set(busca_livro.ESPECIFICACOES), {"livros", "gibis", "vinil", "album"})


class LeituraPorTipoTest(unittest.TestCase):
    def test_livros_mantem_as_mesmas_chaves(self):
        conteudo = json.dumps({"titulo": "Dom Casmurro", "subtitulo": "Romance"})
        with mock.patch.object(busca_livro, "_ler", return_value=resposta_deepseek(conteudo)):
            dados = busca_livro.ler_fotos("chave", [JPEG_MINIMO])
        self.assertEqual(
            set(dados),
            {"titulo", "autor", "editora", "ano_publicacao", "paginas", "isbn13", "isbn10",
             "idioma", "sinopse", "capa_eh_foto"},
        )
        self.assertEqual(dados["titulo"], "Dom Casmurro: Romance")

    def test_gibi_com_nome_de_serie_fica_marcado_como_serie(self):
        conteudo = json.dumps({"titulo": "Watchmen 3", "nome_serie": "Watchmen",
                               "numero_serie": "3", "numero_edicao": 3})
        with mock.patch.object(busca_livro, "_ler", return_value=resposta_deepseek(conteudo)) as ler:
            dados = busca_livro.ler_fotos("chave", [JPEG_MINIMO], "gibis")
        self.assertEqual(dados["nome_serie"], "Watchmen")
        self.assertEqual(dados["numero_serie"], 3)
        self.assertIs(dados["serie"], True)
        prompt = _corpo(ler.call_args[0][0])["messages"][0]["content"][0]["text"]
        self.assertIn("nome_serie", prompt)
        self.assertIn("gibi", prompt)

    def test_gibi_sem_serie_fica_sem_marca(self):
        conteudo = json.dumps({"titulo": "Mafalda", "nome_serie": None})
        with mock.patch.object(busca_livro, "_ler", return_value=resposta_deepseek(conteudo)):
            dados = busca_livro.ler_fotos("chave", [JPEG_MINIMO], "gibis")
        self.assertIsNone(dados["serie"])

    def test_vinil_le_artista_e_gravadora(self):
        conteudo = json.dumps({"titulo": "Abbey Road", "artista": "The Beatles",
                               "gravadora": "Apple", "numero_musicas": "17"})
        with mock.patch.object(busca_livro, "_ler", return_value=resposta_deepseek(conteudo)):
            dados = busca_livro.ler_fotos("chave", [JPEG_MINIMO], "vinil")
        self.assertEqual(dados["artista"], "The Beatles")
        self.assertEqual(dados["gravadora"], "Apple")
        self.assertEqual(dados["numero_musicas"], 17)


class PesquisaPorTipoTest(unittest.TestCase):
    def test_vinil_pesquisa_no_discogs_e_envia_artista(self):
        resposta = {"choices": [{"message": {"content": json.dumps({"titulo": "Abbey Road"})}}]}
        with mock.patch.object(busca_livro, "_ler", return_value=json.dumps(resposta).encode()) as ler:
            busca_livro.pesquisar_na_web("chave", {"titulo": "Abbey Road", "artista": "The Beatles"}, "vinil")
        corpo = _corpo(ler.call_args[0][0])
        self.assertIn("Discogs", corpo["messages"][0]["content"])
        self.assertIn("The Beatles", corpo["messages"][1]["content"])
        self.assertIn("Pesquise este disco de vinil", corpo["messages"][1]["content"])

    def test_livros_continua_usando_a_instrucao_de_livros(self):
        resposta = {"choices": [{"message": {"content": "{}"}}]}
        with mock.patch.object(busca_livro, "_ler", return_value=json.dumps(resposta).encode()) as ler:
            busca_livro.pesquisar_na_web("chave", {"titulo": "X"})
        corpo = _corpo(ler.call_args[0][0])
        self.assertEqual(corpo["messages"][0]["content"], busca_livro.INSTRUCAO_PESQUISA)


class CompletarPorTipoTest(unittest.TestCase):
    def test_album_preenche_copa_ano_e_mantem_o_que_a_foto_trouxe(self):
        lido = {"titulo": "Álbum Copa", "editora": None, "ano_publicacao": 2026,
                "numero_figurinhas": None, "copa_ano": None}
        encontrado = {"editora": "Panini", "ano_publicacao": 2022, "numero_figurinhas": 980,
                      "copa_ano": 2026, "capa_url": "https://m.media-amazon.com/capa.jpg"}
        completo = busca_livro.completar_com_pesquisa(lido, encontrado, "album")
        self.assertEqual(completo["editora"], "Panini")
        self.assertEqual(completo["ano_publicacao"], 2026)
        self.assertEqual(completo["numero_figurinhas"], 980)
        self.assertEqual(completo["copa_ano"], 2026)
        self.assertEqual(completo["capa_url"], "https://m.media-amazon.com/capa.jpg")

    def test_album_descarta_capa_de_host_nao_permitido(self):
        completo = busca_livro.completar_com_pesquisa(
            {"titulo": "Álbum"}, {"capa_url": "https://exemplo.com/capa.jpg"}, "album"
        )
        self.assertNotIn("capa_url", completo)

    def test_gibi_marca_serie_depois_de_completar_o_nome(self):
        lido = {"titulo": "Watchmen 3", "nome_serie": None, "serie": None}
        completo = busca_livro.completar_com_pesquisa(lido, {"nome_serie": "Watchmen"}, "gibis")
        self.assertEqual(completo["nome_serie"], "Watchmen")
        self.assertIs(completo["serie"], True)

    def test_vinil_completa_gravadora_e_numero_de_catalogo(self):
        lido = {"titulo": "Abbey Road", "artista": "The Beatles", "gravadora": None, "numero_catalogo": None}
        encontrado = {"gravadora": "Apple Records", "numero_catalogo": "PCS 7088"}
        completo = busca_livro.completar_com_pesquisa(lido, encontrado, "vinil")
        self.assertEqual(completo["gravadora"], "Apple Records")
        self.assertEqual(completo["numero_catalogo"], "PCS 7088")


class HostsDeCapaTest(unittest.TestCase):
    def test_hosts_de_discogs_mercado_livre_e_panini_sao_aceitos(self):
        for url in (
            "https://i.discogs.com/abc/rs:fit/g:sm/q:90/h:500/w:500/xyz.jpeg",
            "https://img.discogs.com/abc/xyz.jpeg",
            "https://http2.mlstatic.com/D_NQ_NP_123-MLB1_o.webp",
            "https://panini.com.br/media/catalog/product/1/_/1_binder.jpg",
        ):
            with self.subTest(url=url):
                self.assertTrue(busca_livro._capa_permitida(url))

    def test_host_fora_da_lista_continua_recusado(self):
        self.assertFalse(busca_livro._capa_permitida("https://exemplo.com/capa.jpg"))
        self.assertFalse(busca_livro._capa_permitida("http://i.discogs.com/capa.jpg"))
