"""Testes da conversão de imagens: qualquer formato entra, e o catálogo guarda JPG, PNG ou WEBP."""

import io
import unittest

from PIL import Image

from app import imagem


def gerar(formato, modo="RGB", **opcoes):
    buffer = io.BytesIO()
    Image.new(modo, (40, 30), (200, 80, 20, 255) if "A" in modo else (200, 80, 20)).save(buffer, format=formato, **opcoes)
    return buffer.getvalue()


class FormatosTest(unittest.TestCase):
    def test_jpg_png_webp_passam_sem_mudanca(self):
        for formato in ("JPEG", "PNG", "WEBP"):
            dados = gerar(formato)
            saida, extensao = imagem.normalizar(dados)
            self.assertEqual(saida, dados, formato)
            self.assertIn(extensao, ("jpg", "png", "webp"))

    def test_avif_vira_jpg(self):
        saida, extensao = imagem.normalizar(gerar("AVIF"))
        self.assertEqual(extensao, "jpg")
        self.assertEqual(Image.open(io.BytesIO(saida)).format, "JPEG")

    def test_gif_bmp_e_tiff_viram_jpg(self):
        for formato in ("GIF", "BMP", "TIFF"):
            saida, extensao = imagem.normalizar(gerar(formato))
            self.assertEqual(extensao, "jpg", formato)
            self.assertEqual(Image.open(io.BytesIO(saida)).format, "JPEG", formato)

    def test_imagem_com_transparencia_vira_png(self):
        saida, extensao = imagem.normalizar(gerar("GIF", modo="P", transparency=0))
        self.assertEqual(extensao, "png")
        self.assertEqual(Image.open(io.BytesIO(saida)).format, "PNG")

    def test_heic_do_iphone_e_aceito(self):
        try:
            dados = gerar("HEIF")
        except (KeyError, OSError, ValueError):
            self.skipTest("este ambiente não consegue gerar HEIC")
        saida, extensao = imagem.normalizar(dados)
        self.assertEqual(extensao, "jpg")
        self.assertEqual(Image.open(io.BytesIO(saida)).format, "JPEG")


class RecusaTest(unittest.TestCase):
    def test_texto_nao_e_imagem(self):
        with self.assertRaises(ValueError):
            imagem.normalizar(b"isto e texto")

    def test_vazio_nao_e_imagem(self):
        with self.assertRaises(ValueError):
            imagem.normalizar(b"")

    def test_html_de_captcha_nao_e_imagem(self):
        self.assertFalse(imagem.e_imagem(b"<html>captcha</html>"))


if __name__ == "__main__":
    unittest.main()


class ReduzirTest(unittest.TestCase):
    def test_foto_grande_e_reduzida_para_leitura(self):
        buffer = io.BytesIO()
        Image.new("RGB", (3468, 4624), (200, 200, 200)).save(buffer, format="JPEG", quality=95)
        saida = imagem.reduzir(buffer.getvalue())
        imagem_saida = Image.open(io.BytesIO(saida))
        self.assertEqual(imagem_saida.format, "JPEG")
        self.assertLessEqual(max(imagem_saida.size), 1600)
        self.assertLess(len(saida), len(buffer.getvalue()))

    def test_foto_pequena_passa_sem_mudanca(self):
        dados = gerar("JPEG")
        self.assertEqual(imagem.reduzir(dados), dados)
