"""Aceita qualquer formato de imagem e devolve JPG, PNG ou WEBP, que é o que o catálogo guarda.

Formatos lidos pelo Pillow (JPG, PNG, WEBP, GIF, BMP, TIFF, AVIF etc.) e HEIC/HEIF (fotos do iPhone,
via pillow-heif). JPG, PNG e WEBP passam sem mudança; os demais viram JPG (ou PNG, se tiverem transparência).
"""

from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # sem pillow-heif, só HEIC fica de fora
    pass

MENSAGEM_INVALIDA = "Não consegui ler esta imagem. Tente outro arquivo ou outra foto."
_PASSA_DIRETO = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "WEBP": ("webp", "image/webp")}


def normalizar(dados):
    """Devolve (bytes, extensao) em jpg, png ou webp. Levanta ValueError se não for uma imagem."""
    if not dados:
        raise ValueError(MENSAGEM_INVALIDA)
    try:
        with Image.open(BytesIO(dados)) as original:
            formato = original.format
            if formato in _PASSA_DIRETO:
                return dados, _PASSA_DIRETO[formato][0]

            imagem = ImageOps.exif_transpose(original)
            tem_transparencia = imagem.mode in ("RGBA", "LA") or (
                imagem.mode == "P" and "transparency" in imagem.info
            )
            saida = BytesIO()
            if tem_transparencia:
                imagem.convert("RGBA").save(saida, format="PNG", optimize=True)
                return saida.getvalue(), "png"
            imagem.convert("RGB").save(saida, format="JPEG", quality=92)
            return saida.getvalue(), "jpg"
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as falha:
        raise ValueError(MENSAGEM_INVALIDA) from falha


def e_imagem(dados):
    """True se o Pillow consegue ler o conteúdo como imagem."""
    try:
        normalizar(dados)
    except ValueError:
        return False
    return True


def reduzir(dados, lado_maximo=1600):
    """Diminui a foto para a leitura pela IA. Fotos grandes (ex.: 4 MB de celular) podem ser recusadas pela API.
    Se a foto já cabe no limite, devolve os mesmos bytes."""
    with Image.open(BytesIO(dados)) as original:
        imagem = ImageOps.exif_transpose(original)
        if max(imagem.size) <= lado_maximo:
            return dados
        imagem.thumbnail((lado_maximo, lado_maximo))
        saida = BytesIO()
        if imagem.mode in ("RGBA", "LA") or (imagem.mode == "P" and "transparency" in imagem.info):
            imagem.convert("RGBA").save(saida, format="PNG", optimize=True)
        else:
            imagem.convert("RGB").save(saida, format="JPEG", quality=90)
        return saida.getvalue()
