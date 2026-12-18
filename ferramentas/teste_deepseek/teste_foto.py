"""Teste manual: duas chamadas à DeepSeek para cadastrar um livro a partir de uma foto.

1. Leitura da foto: a DeepSeek lê as fotos e devolve título, autor, editora etc. do que aparece nelas.
2. Pesquisa na web: a DeepSeek, com a ferramenta de busca na web, procura o livro pelo nome
   (Amazon Brasil primeiro) e completa os campos que a leitura não trouxe (ISBN, páginas, sinopse, capa).

As duas chamadas são as mesmas que o cadastro pela foto do site usa (app/busca_livro.py).

Uso, a partir da pasta do projeto:
    .\\.venv\\Scripts\\python.exe ferramentas\\teste_deepseek\\teste_foto.py

O script pede a chave da API (ela não aparece ao digitar e não é gravada em lugar nenhum)
e o caminho da foto. Aceita qualquer formato que o Pillow lê (JPG, PNG, WEBP, AVIF, HEIC, GIF, BMP, TIFF).
"""

import getpass
import json
import os
import sys
import time

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, RAIZ)

from app import busca_livro, imagem  # noqa: E402


def main():
    chave = getpass.getpass("Chave da API DeepSeek (não aparece ao digitar): ").strip()
    if not chave:
        print("Chave vazia. Nada foi enviado.")
        return 1

    caminho = input("Caminho da foto: ").strip().strip('"').strip("'")
    if not os.path.isfile(caminho):
        print(f"Arquivo não encontrado: {caminho}")
        return 1

    with open(caminho, "rb") as arquivo:
        bruto = arquivo.read()
    try:
        dados, extensao = imagem.normalizar(bruto)
    except ValueError as falha:
        print(f"Foto inválida: {falha}")
        return 1
    print(f"Foto lida ({len(bruto)} bytes, convertida para {extensao.upper()}).")

    inicio_total = time.perf_counter()

    print("1/2 Lendo a foto com a DeepSeek...")
    inicio = time.perf_counter()
    try:
        lido = busca_livro.ler_fotos(chave, [dados])
    except busca_livro.BuscaIndisponivel as falha:
        print(f"Erro na leitura da foto: {falha}")
        return 1
    tempo_leitura = time.perf_counter() - inicio
    print(json.dumps(lido, ensure_ascii=False, indent=2))

    print("2/2 Pesquisando o livro na web com a DeepSeek...")
    inicio = time.perf_counter()
    try:
        encontrado, links = busca_livro.pesquisar_na_web(chave, lido)
    except busca_livro.BuscaIndisponivel as falha:
        print(f"Erro na pesquisa: {falha}")
        return 1
    tempo_pesquisa = time.perf_counter() - inicio

    completo = busca_livro.completar_com_pesquisa(lido, encontrado)
    completo["fontes"] = links
    print()
    print("JSON final:")
    print(json.dumps(completo, ensure_ascii=False, indent=2))

    tempo_total = time.perf_counter() - inicio_total
    print()
    print("Tempos:")
    print(f"  leitura da foto:   {tempo_leitura:6.1f} s")
    print(f"  pesquisa na web:   {tempo_pesquisa:6.1f} s")
    print(f"  total:             {tempo_total:6.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
