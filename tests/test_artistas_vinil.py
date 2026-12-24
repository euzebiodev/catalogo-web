"""Artistas do vinil: gravados em lp_artista e lidos de volta. Usa o banco do .env e remove o que cria."""

import os
import unittest

import psycopg
from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402
from app import edicao  # noqa: E402

URL = os.environ["DATABASE_URL"]
CODIGO = "V995"


def limpar():
    with psycopg.connect(URL) as conexao:
        conexao.execute("DELETE FROM lp_vinil WHERE codigo = %s", (CODIGO,))
        conexao.execute("DELETE FROM pessoa WHERE nome LIKE 'Artista de teste%'")


def artistas_no_banco(codigo):
    with psycopg.connect(URL) as conexao:
        return [r[0] for r in conexao.execute(
            """SELECT p.nome FROM lp_artista la JOIN pessoa p ON p.id = la.pessoa_id
                 JOIN lp_vinil v ON v.id = la.lp_id WHERE v.codigo = %s ORDER BY p.nome""",
            (codigo,),
        ).fetchall()]


def formulario_valido(**alterados):
    """Valores do formulário de vinil já convertidos, como a rota de edição faz."""
    form = {"titulo": "Disco de teste", "codigo": CODIGO, **alterados}
    valores, erros = edicao.ler_formulario("vinil", form)
    if erros:
        raise AssertionError(erros)
    return valores


class ArtistasDoVinilTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        limpar()
        cls.app = create_app()

    @classmethod
    def tearDownClass(cls):
        limpar()

    def setUp(self):
        # Cada teste começa com o mesmo disco, com dois artistas.
        limpar()
        edicao.criar(self.app, "vinil", CODIGO,
                     {"titulo": "Disco de teste", "artistas": "Artista de teste A, Artista de teste B"})

    def test_criar_grava_os_artistas(self):
        self.assertEqual(artistas_no_banco(CODIGO), ["Artista de teste A", "Artista de teste B"])

    def test_leitura_mostra_os_artistas(self):
        item = edicao.ler_para_edicao(self.app, "vinil", CODIGO)
        self.assertEqual(item["artistas"], "Artista de teste A, Artista de teste B")

    def test_editar_troca_a_lista_de_artistas(self):
        valores = formulario_valido(artistas="Artista de teste C")
        self.assertTrue(edicao.salvar(self.app, "vinil", CODIGO, valores))
        self.assertEqual(artistas_no_banco(CODIGO), ["Artista de teste C"])

    def test_vinil_sem_artista_limpa_a_lista(self):
        valores = formulario_valido(artistas="")
        self.assertTrue(edicao.salvar(self.app, "vinil", CODIGO, valores))
        self.assertEqual(artistas_no_banco(CODIGO), [])


if __name__ == "__main__":
    unittest.main()
