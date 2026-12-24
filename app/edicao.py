"""Edição manual dos campos de livros, gibis e vinis.

Só os campos listados em CAMPOS são alterados. Autores, gêneros e faixas não
entram aqui. Editora, estante e gravadora são informadas pelo nome; se o nome
ainda não existir, ele é cadastrado.
"""

import os
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import NamedTuple, Optional

from . import copa, imagem

from .db import fetch_all, fetch_one


class Campo(NamedTuple):
    chave: str  # nome do campo no formulário e parâmetro do UPDATE
    coluna: str  # coluna gravada no banco (nas referências, a coluna _id)
    tipo: str  # texto, longo, inteiro, dinheiro, data ou referencia
    rotulo: str
    tabela_ref: Optional[str] = None  # tabela de nomes, nas referências
    obrigatorio: bool = False
    tamanho: int = 200  # tamanho máximo do texto
    faixa: tuple = (0, 100000)  # limites do inteiro


_ANO = Campo("ano_publicacao", "ano_publicacao", "inteiro", "Ano de publicação", faixa=(0, 2100))
_PRECO = Campo("preco", "preco", "dinheiro", "Preço (R$)")
_AQUISICAO = Campo("aquisicao_data", "aquisicao_data", "data", "Data de aquisição")
_CONSERVACAO = Campo("conservacao", "conservacao", "texto", "Conservação")
_FONTE_CAPA = Campo("capa_fonte", "capa_fonte", "texto", "Fonte da capa", tamanho=300)
_ESTANTE = Campo("estante", "estante_id", "referencia", "Estante", tabela_ref="estante")
_EDITORA = Campo("editora", "editora_id", "referencia", "Editora", tabela_ref="editora")
_ENCADERNACAO = Campo("encadernacao", "encadernacao", "texto", "Encadernação")
# Tamanhos iguais aos das colunas (isbn10 varchar(10), isbn13 varchar(17)). O ISBN-10 é
# gravado só com dígitos (e X final), como no acervo; hífens e espaços são retirados.
_ISBN10 = Campo("isbn10", "isbn10", "texto", "ISBN-10", tamanho=10)
_ISBN13 = Campo("isbn13", "isbn13", "texto", "ISBN-13", tamanho=17)
_CLUBE = Campo("clube_do_livro", "clube_do_livro", "texto", "Clube do Livro")
_PAGINAS = Campo("paginas", "paginas", "inteiro", "Páginas", faixa=(0, 100000))
# Exemplar autografado: vale para todos os tipos (ver db/migracoes/021_autografado.sql).
_AUTOGRAFADO = Campo("autografado", "autografado", "booleano", "Autografado")

CAMPOS = {
    "livros": {
        "tabela": "livro",
        "campos": [
            Campo("titulo", "titulo", "texto", "Título", obrigatorio=True),
            # Sem coluna própria: os autores ficam na tabela livro_autor (ver _salvar_autores).
            Campo("autores", None, "texto", "Autor(es)", tamanho=500),
            Campo("generos", None, "texto", "Gêneros", tamanho=500),
            _EDITORA,
            _ESTANTE,
            _PAGINAS,
            _ANO,
            Campo("lingua", "lingua", "texto", "Idioma"),
            Campo("edicao", "edicao", "texto", "Edição"),
            _ENCADERNACAO,
            _ISBN10,
            _ISBN13,
            _CLUBE,
            # Marcador do livro: true quando a edição veio com pôster, marcador, agenda etc.
            Campo("tem_conteudo_extra", "tem_conteudo_extra", "booleano", "Tem conteúdo extra"),
            _CONSERVACAO,
            _AUTOGRAFADO,
            _AQUISICAO,
            _PRECO,
            _FONTE_CAPA,
            Campo("nota", "nota", "longo", "Observações", tamanho=5000),
            Campo("sinopse", "sinopse", "longo", "Sinopse", tamanho=5000),
        ],
    },
    "gibis": {
        "tabela": "gibi",
        "campos": [
            Campo("titulo", "titulo", "texto", "Título", obrigatorio=True),
            Campo("categoria", "categoria", "texto", "Categoria"),
            Campo("generos", None, "texto", "Gêneros", tamanho=500),
            # Série: cada número é um item do acervo (ver db/migracoes/020_gibi_serie_individual.sql).
            # A caixa diz que o gibi faz parte de uma série; o nome e o número dizem qual.
            Campo("serie", "serie", "booleano", "Série"),
            Campo("nome_serie", "nome_serie", "texto", "Nome da série"),
            Campo("numero_serie", "numero_serie", "inteiro", "Número da série", faixa=(0, 100000)),
            Campo("numero_edicao", "numero_edicao", "inteiro", "Número da edição/volume", faixa=(0, 100000)),
            _EDITORA,
            _ESTANTE,
            _PAGINAS,
            _ANO,
            _ENCADERNACAO,
            _ISBN10,
            _ISBN13,
            _CLUBE,
            _CONSERVACAO,
            _AUTOGRAFADO,
            _AQUISICAO,
            _PRECO,
            _FONTE_CAPA,
            Campo("sinopse", "sinopse", "longo", "Sinopse", tamanho=5000),
            Campo("nota", "nota", "longo", "Observações", tamanho=5000),
        ],
    },
    "vinil": {
        "tabela": "lp_vinil",
        "campos": [
            Campo("titulo", "titulo", "texto", "Título", obrigatorio=True),
            # Sem coluna própria: os artistas ficam na tabela lp_artista (ver _salvar_artistas).
            Campo("artistas", None, "texto", "Artista(s)", tamanho=500),
            Campo("generos", None, "texto", "Gêneros", tamanho=500),
            Campo("gravadora", "gravadora_id", "referencia", "Gravadora", tabela_ref="gravadora"),
            _ESTANTE,
            Campo("numero_musicas", "numero_musicas", "inteiro", "Número de faixas", faixa=(0, 500)),
            _ANO,
            Campo("numero_catalogo", "numero_catalogo", "texto", "Número de catálogo"),
            _CONSERVACAO,
            _AUTOGRAFADO,
            _AQUISICAO,
            _PRECO,
            _FONTE_CAPA,
            Campo("notas", "notas", "longo", "Observações", tamanho=5000),
        ],
    },
    "album": {
        "tabela": "album_figurinha",
        "campos": [
            Campo("titulo", "titulo", "texto", "Título", obrigatorio=True),
            _EDITORA,
            _ESTANTE,
            Campo("numero_figurinhas", "numero_figurinhas", "inteiro", "Número de figurinhas", faixa=(0, 5000)),
            # Edição da Copa do Mundo: 2022 ou 2026 (ver app/copa.py). Em branco nos demais álbuns.
            Campo("copa_ano", "copa_ano", "inteiro", "Ano da Copa do Mundo (2022 ou 2026)", faixa=(1900, 2100)),
            Campo("tem_extra", "tem_extra", "booleano", "Tem conteúdo extra"),
            Campo("extra_descricao", "extra_descricao", "longo", "Descrição do conteúdo extra", tamanho=1000),
            Campo("extra_total", "extra_total", "inteiro", "Número de itens extras", faixa=(0, 5000)),
            _ANO,
            _CONSERVACAO,
            _AUTOGRAFADO,
            _AQUISICAO,
            _PRECO,
            _FONTE_CAPA,
            Campo("notas", "notas", "longo", "Observações", tamanho=5000),
        ],
    },
}


# Gêneros ficam em tabelas de ligação: (tabela, coluna que aponta para o item).
LIGACAO_GENERO = {
    "livros": ("livro_genero", "livro_id"),
    "gibis": ("gibi_genero", "gibi_id"),
    "vinil": ("lp_genero", "lp_id"),
}


def campos_formulario(tipo):
    """Campos para desenhar o formulário, na ordem em que aparecem."""
    return [
        {
            "chave": c.chave,
            "rotulo": c.rotulo,
            "tipo": c.tipo,
            "longo": c.tipo == "longo",
            "obrigatorio": c.obrigatorio,
            "tipo_entrada": "date" if c.tipo == "data" else "text",
            "modo_teclado": {"inteiro": "numeric", "dinheiro": "decimal"}.get(c.tipo, ""),
        }
        for c in CAMPOS[tipo]["campos"]
    ]


def _sql_leitura(tipo):
    tabela = CAMPOS[tipo]["tabela"]
    colunas = ["t.codigo"]
    for c in CAMPOS[tipo]["campos"]:
        if c.chave == "autores":
            colunas.append(
                "(SELECT string_agg(p.nome, ', ' ORDER BY p.nome) FROM livro_autor la "
                "JOIN pessoa p ON p.id = la.pessoa_id WHERE la.livro_id = t.id) AS " + c.chave
            )
        elif c.chave == "artistas":
            colunas.append(
                "(SELECT string_agg(p.nome, ', ' ORDER BY p.nome) FROM lp_artista la "
                "JOIN pessoa p ON p.id = la.pessoa_id WHERE la.lp_id = t.id) AS " + c.chave
            )
        elif c.chave == "generos":
            ligacao, coluna_item = LIGACAO_GENERO[tipo]
            colunas.append(
                f"(SELECT string_agg(g.nome, ', ' ORDER BY g.nome) FROM {ligacao} lg "
                f"JOIN genero g ON g.id = lg.genero_id WHERE lg.{coluna_item} = t.id) AS generos"
            )
        elif c.tipo == "referencia":
            colunas.append(
                f"(SELECT r.nome FROM {c.tabela_ref} r WHERE r.id = t.{c.coluna}) AS {c.chave}"
            )
        else:
            colunas.append(f"t.{c.coluna} AS {c.chave}")
    return f"SELECT {', '.join(colunas)} FROM {tabela} t WHERE t.codigo = %s AND NOT t.excluido"


def _como_texto(campo, valor):
    if campo.tipo == "booleano":
        return "1" if valor else ""
    if valor is None:
        return ""
    if campo.tipo == "dinheiro":
        return f"{valor:.2f}".replace(".", ",")
    if campo.tipo == "data":
        return valor.isoformat()
    return str(valor)


def ler_para_edicao(app, tipo, codigo):
    """Valores atuais do item, já como texto de formulário. None se o item não existe."""
    linha = fetch_one(app, _sql_leitura(tipo), (codigo,))
    if linha is None:
        return None
    return {c.chave: _como_texto(c, linha[c.chave]) for c in CAMPOS[tipo]["campos"]}


def _converter(campo, bruto):
    if campo.tipo == "booleano":
        # Caixa de marcar: o navegador envia "on" só quando está marcada.
        return bruto == "on"

    if not bruto:
        if campo.obrigatorio:
            raise ValueError("preencha este campo")
        return None

    if campo.chave == "isbn10":
        bruto = re.sub(r"[\s-]", "", bruto).upper()
        if not re.fullmatch(r"[0-9]{9}[0-9X]", bruto):
            raise ValueError("use 10 dígitos (o último pode ser X), com ou sem hífens")
        return bruto

    if campo.tipo in ("texto", "longo", "referencia"):
        if len(bruto) > campo.tamanho:
            raise ValueError(f"use no máximo {campo.tamanho} caracteres")
        return bruto

    if campo.tipo == "inteiro":
        if not bruto.isdigit():
            raise ValueError("use só números")
        numero = int(bruto)
        minimo, maximo = campo.faixa
        if not minimo <= numero <= maximo:
            raise ValueError(f"deve estar entre {minimo} e {maximo}")
        return numero

    if campo.tipo == "dinheiro":
        try:
            valor = Decimal(bruto.replace(",", "."))
        except InvalidOperation:
            raise ValueError("use um valor como 89,90")
        if valor < 0 or valor > 1_000_000:
            raise ValueError("valor fora do intervalo")
        return valor.quantize(Decimal("0.01"))

    if campo.tipo == "data":
        try:
            return date.fromisoformat(bruto)
        except ValueError:
            raise ValueError("use o formato AAAA-MM-DD")

    raise ValueError("tipo de campo desconhecido")


def ler_formulario(tipo, form):
    """Valida o formulário. Devolve os valores convertidos e a lista de erros."""
    valores = {}
    erros = []
    for campo in CAMPOS[tipo]["campos"]:
        bruto = form.get(campo.chave, "").strip()
        try:
            valores[campo.chave] = _converter(campo, bruto)
        except ValueError as erro:
            erros.append(f"{campo.rotulo}: {erro}")
    if tipo == "album" and valores.get("copa_ano") is not None:
        ano = valores["copa_ano"]
        if copa.ano_valido(ano):
            # Álbum de Copa tem sempre o total de figurinhas da edição oficial.
            valores["numero_figurinhas"] = copa.total(ano)
        else:
            erros.append(
                "Ano da Copa do Mundo: use " + " ou ".join(str(a) for a in copa.ANOS)
            )
    return valores, erros


def _id_da_referencia(conn, tabela, nome):
    """Id do nome informado; cadastra o nome se ele ainda não existir."""
    if not nome:
        return None
    linha = conn.execute(f"SELECT id FROM {tabela} WHERE nome = %s", (nome,)).fetchone()
    if linha:
        return linha["id"]
    linha = conn.execute(f"INSERT INTO {tabela} (nome) VALUES (%s) RETURNING id", (nome,)).fetchone()
    return linha["id"]


def _pares_para_banco(conn, cfg, valores):
    """Coluna -> valor, já convertido para o banco (referências viram id). Autores ficam de fora."""
    pares = {}
    for campo in cfg["campos"]:
        if campo.coluna is None:
            continue  # autores: gravados à parte, em livro_autor
        valor = valores.get(campo.chave)
        if campo.tipo == "booleano":
            # Caixa desmarcada (ou ausente) vale falso: a coluna não aceita nulo.
            valor = bool(valor)
        elif campo.tipo == "referencia":
            valor = _id_da_referencia(conn, campo.tabela_ref, valor)
        pares[campo.coluna] = valor
    if cfg["tabela"] == "album_figurinha":
        # Coluna antiga (migração 022), mantida em sincronia com copa_ano: true quando o
        # álbum tem edição de Copa do Mundo.
        pares["copa_mundo"] = valores.get("copa_ano") is not None
    return pares


def salvar(app, tipo, codigo, valores):
    """Grava os campos do item numa transação. False se o item não existe."""
    cfg = CAMPOS[tipo]

    with app.extensions["db_pool_escrita"].connection() as conn:
        with conn.transaction():
            pares = _pares_para_banco(conn, cfg, valores)
            atribuicoes = [f"{coluna} = %({coluna})s" for coluna in pares]
            cursor = conn.execute(
                f"UPDATE {cfg['tabela']} SET {', '.join(atribuicoes)}"
                " WHERE codigo = %(codigo)s AND NOT excluido RETURNING id",
                {**pares, "codigo": codigo},
            )
            linha = cursor.fetchone()
            if linha is None:
                return False
            _depois_de_gravar(conn, tipo, linha["id"], valores)
            return True


def excluir(app, tipo, codigo):
    """Exclusão de verdade: apaga o registro do item (autores, gêneros e extras saem junto, por ON DELETE CASCADE).

    False se o item não existe ou já está excluído.
    """
    with app.extensions["db_pool_escrita"].connection() as conn:
        cursor = conn.execute(
            f"DELETE FROM {CAMPOS[tipo]['tabela']} WHERE codigo = %s AND NOT excluido",
            (codigo,),
        )
        return cursor.rowcount == 1


def criar(app, tipo, codigo, valores):
    """Insere um item novo com o código informado. Levanta UniqueViolation se código ou ISBN já existem."""
    cfg = CAMPOS[tipo]
    with app.extensions["db_pool_escrita"].connection() as conn:
        with conn.transaction():
            pares = _pares_para_banco(conn, cfg, valores)
            pares["codigo"] = codigo
            colunas = ", ".join(pares)
            marcas = ", ".join(f"%({coluna})s" for coluna in pares)
            linha = conn.execute(
                f"INSERT INTO {cfg['tabela']} ({colunas}) VALUES ({marcas}) RETURNING id",
                pares,
            ).fetchone()
            _depois_de_gravar(conn, tipo, linha["id"], valores)


def _depois_de_gravar(conn, tipo, item_id, valores):
    if "autores" in valores:
        _salvar_autores(conn, item_id, valores["autores"])
    if "artistas" in valores and tipo == "vinil":
        _salvar_artistas(conn, item_id, valores["artistas"])
    if "generos" in valores and tipo in LIGACAO_GENERO:
        _salvar_generos(conn, tipo, item_id, valores["generos"])
    if tipo == "album":
        # Total de figurinhas define se o álbum está completo.
        _recalcular_completo(conn, item_id)


# Código sugerido para item novo: letra usual do tipo + número seguinte (o usuário pode trocar).
PREFIXO_NOVO = {"livros": ("L", 4), "gibis": ("H", 4), "vinil": ("V", 3), "album": ("F", 4)}
PADRAO_CODIGO = re.compile(r"^[A-Z][0-9]{2,6}$")


def proximo_codigo(app, tipo):
    prefixo, largura = PREFIXO_NOVO[tipo]
    linhas = fetch_all(
        app,
        f"SELECT codigo FROM {CAMPOS[tipo]['tabela']} WHERE codigo ~ %s",
        (f"^{prefixo}[0-9]+$",),
    )
    maior = max((int(linha["codigo"][len(prefixo):]) for linha in linhas), default=0)
    return f"{prefixo}{maior + 1:0{largura}d}"


def validar_codigo(bruto):
    """Devolve (codigo, erro). Código: uma letra e de 2 a 6 números, como L0062 ou V002."""
    codigo = (bruto or "").strip().upper()
    if not codigo:
        return codigo, "Código: preencha este campo"
    if not PADRAO_CODIGO.match(codigo):
        return codigo, "Código: use uma letra e de 2 a 6 números (ex.: L0070)"
    return codigo, None


def figurinhas_do_album(app, codigo):
    """Total de figurinhas, as marcadas e se está completo. None se o álbum não existe."""
    linha = fetch_one(
        app,
        "SELECT id, COALESCE(numero_figurinhas, 0) AS total, completo, copa_ano"
        " FROM album_figurinha WHERE codigo = %s",
        (codigo,),
    )
    if linha is None:
        return None
    marcadas = fetch_all(
        app,
        "SELECT numero FROM album_figurinha_marcada WHERE album_id = %s ORDER BY numero",
        (linha["id"],),
    )
    ano = linha["copa_ano"]
    return {
        "total": total_do_album(linha),
        "marcadas": {m["numero"] for m in marcadas},
        "completo": linha["completo"],
        "copa": ano is not None,
        # Seções do álbum de Copa (sigla e número). Vazio nos demais álbuns.
        "secoes": copa.secoes_com_numeros(ano) if ano is not None else [],
    }


def total_do_album(linha):
    """Total de figurinhas do álbum: o da edição da Copa, quando houver; senão o informado."""
    ano = linha["copa_ano"]
    if ano is not None:
        return copa.total(ano)
    return linha["total"] or 0


def salvar_figurinhas(app, codigo, marcadas):
    """Grava as figurinhas marcadas e recalcula o campo completo. False se o álbum não existe.

    Números fora de 1 até o total do álbum são ignorados.
    """
    with app.extensions["db_pool_escrita"].connection() as conn:
        with conn.transaction():
            linha = conn.execute(
                "SELECT id, COALESCE(numero_figurinhas, 0) AS total, copa_ano"
                " FROM album_figurinha WHERE codigo = %s",
                (codigo,),
            ).fetchone()
            if linha is None:
                return False
            total = total_do_album(linha)
            validas = sorted({n for n in marcadas if 1 <= n <= total})
            conn.execute("DELETE FROM album_figurinha_marcada WHERE album_id = %s", (linha["id"],))
            for numero in validas:
                conn.execute(
                    "INSERT INTO album_figurinha_marcada (album_id, numero) VALUES (%s, %s)",
                    (linha["id"], numero),
                )
            _recalcular_completo(conn, linha["id"])
            return True


def _recalcular_completo(conn, album_id):
    """Completo = sim quando todas as figurinhas de 1 até o total estão marcadas (e há total)."""
    linha = conn.execute(
        "SELECT COALESCE(numero_figurinhas, 0) AS total, copa_ano FROM album_figurinha WHERE id = %s",
        (album_id,),
    ).fetchone()
    total = total_do_album(linha)
    conn.execute(
        """UPDATE album_figurinha a
              SET completo = (%(total)s > 0
                  AND (SELECT count(*) FROM album_figurinha_marcada m
                        WHERE m.album_id = a.id AND m.numero BETWEEN 1 AND %(total)s)
                      = %(total)s)
            WHERE a.id = %(id)s""",
        {"id": album_id, "total": total},
    )


def extras_do_album(app, codigo):
    """Itens extras do álbum: total e os marcados. None se o álbum não existe."""
    linha = fetch_one(
        app,
        "SELECT id, COALESCE(extra_total, 0) AS total FROM album_figurinha WHERE codigo = %s",
        (codigo,),
    )
    if linha is None:
        return None
    marcados = fetch_all(
        app,
        "SELECT numero FROM album_extra_marcado WHERE album_id = %s ORDER BY numero",
        (linha["id"],),
    )
    return {"total": linha["total"], "marcadas": {m["numero"] for m in marcados}}


def salvar_extras(app, codigo, marcados):
    """Grava os itens extras marcados. Números fora de 1 até o total são ignorados."""
    with app.extensions["db_pool_escrita"].connection() as conn:
        with conn.transaction():
            linha = conn.execute(
                "SELECT id, COALESCE(extra_total, 0) AS total FROM album_figurinha WHERE codigo = %s",
                (codigo,),
            ).fetchone()
            if linha is None:
                return False
            validos = sorted({n for n in marcados if 1 <= n <= linha["total"]})
            conn.execute("DELETE FROM album_extra_marcado WHERE album_id = %s", (linha["id"],))
            for numero in validos:
                conn.execute(
                    "INSERT INTO album_extra_marcado (album_id, numero) VALUES (%s, %s)",
                    (linha["id"], numero),
                )
            return True


def _salvar_generos(conn, tipo, item_id, texto):
    """Substitui os gêneros do item pelos nomes informados, separados por vírgula.

    Gênero que ainda não existe é cadastrado em genero.
    """
    ligacao, coluna_item = LIGACAO_GENERO[tipo]
    nomes = []
    for nome in (texto or "").split(","):
        nome = nome.strip()
        if nome and nome not in nomes:
            nomes.append(nome)
    conn.execute(f"DELETE FROM {ligacao} WHERE {coluna_item} = %s", (item_id,))
    for nome in nomes:
        genero = conn.execute("SELECT id FROM genero WHERE nome = %s", (nome,)).fetchone()
        if genero is None:
            genero = conn.execute("INSERT INTO genero (nome) VALUES (%s) RETURNING id", (nome,)).fetchone()
        conn.execute(
            f"INSERT INTO {ligacao} ({coluna_item}, genero_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (item_id, genero["id"]),
        )


def _salvar_autores(conn, livro_id, texto):
    """Substitui os autores do livro pelos nomes informados, separados por vírgula."""
    _salvar_pessoas(conn, "livro_autor", "livro_id", livro_id, texto)


def _salvar_artistas(conn, lp_id, texto):
    """Substitui os artistas do vinil pelos nomes informados, separados por vírgula."""
    _salvar_pessoas(conn, "lp_artista", "lp_id", lp_id, texto)


def _salvar_pessoas(conn, ligacao, coluna_item, item_id, texto):
    """Troca as pessoas ligadas ao item. Nome que ainda não existe é cadastrado em pessoa."""
    nomes = []
    for nome in (texto or "").split(","):
        nome = nome.strip()
        if nome and nome not in nomes:
            nomes.append(nome)
    conn.execute(f"DELETE FROM {ligacao} WHERE {coluna_item} = %s", (item_id,))
    for nome in nomes:
        pessoa = conn.execute("SELECT id FROM pessoa WHERE nome = %s", (nome,)).fetchone()
        if pessoa is None:
            pessoa = conn.execute("INSERT INTO pessoa (nome) VALUES (%s) RETURNING id", (nome,)).fetchone()
        conn.execute(
            f"INSERT INTO {ligacao} ({coluna_item}, pessoa_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (item_id, pessoa["id"]),
        )


# Troca de capa: a imagem vai para CAPAS_DIR/<pasta>/<codigo>.<ext> e o banco aponta para ela.

PASTA_CAPA = {"livros": "livro", "gibis": "gibi", "vinil": "lp", "album": "album"}
def tipo_da_imagem(dados):
    """Confere o conteúdo do arquivo, não o nome. Devolve a extensão ou None."""
    if dados[:3] == b"\xff\xd8\xff":
        return "jpg"
    if dados[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "webp"
    return None


def capa_atual(app, tipo, codigo):
    """Caminho relativo da capa atual do item, ou None."""
    linha = fetch_one(
        app,
        f"SELECT capa_arquivo FROM {CAMPOS[tipo]['tabela']} WHERE codigo = %s",
        (codigo,),
    )
    return linha["capa_arquivo"] if linha else None


def trocar_capa(app, tipo, codigo, dados):
    """Grava a nova capa e aponta o item para ela. False se o item não existe.

    Levanta ValueError se o arquivo for grande demais ou não for JPG, PNG ou WEBP.
    """
    dados, extensao = imagem.normalizar(dados)

    pasta = PASTA_CAPA[tipo]
    relativo = f"{pasta}/{codigo}.{extensao}"
    raiz = app.config["CAPAS_DIR"]
    destino = os.path.join(raiz, pasta, f"{codigo}.{extensao}")
    temporario = destino + ".tmp"
    anterior = capa_atual(app, tipo, codigo)

    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(temporario, "wb") as arquivo:
        arquivo.write(dados)
    try:
        with app.extensions["db_pool_escrita"].connection() as conn:
            cursor = conn.execute(
                f"UPDATE {CAMPOS[tipo]['tabela']} SET capa_arquivo = %s WHERE codigo = %s AND NOT excluido",
                (relativo, codigo),
            )
            atualizou = cursor.rowcount == 1
        if not atualizou:
            return False
        os.replace(temporario, destino)
    finally:
        if os.path.exists(temporario):
            os.remove(temporario)

    # Se a extensão mudou (ex.: .jpg virou .png), a capa antiga não serve mais.
    if anterior and anterior != relativo:
        antigo = os.path.join(raiz, anterior)
        if os.path.exists(antigo):
            os.remove(antigo)
    return True


# Conteúdo extra dos livros: pôster, marcadores, agendas, minilivros e afins.
# Cada item tem nome, descrição e, quando houver, uma foto. A foto fica em
# CAPAS_DIR/extras/livro/<codigo>-<id>.<ext> e é servida pela mesma rota das capas.

PASTA_EXTRA = "extras/livro"


def extras_do_livro(app, codigo):
    """Itens extras do livro, na ordem em que foram cadastrados. None se o livro não existe."""
    linha = fetch_one(app, "SELECT id FROM livro WHERE codigo = %s AND NOT excluido", (codigo,))
    if linha is None:
        return None
    return fetch_all(
        app,
        """SELECT id, nome, descricao, foto_arquivo
             FROM livro_extra
            WHERE livro_id = %s
            ORDER BY ordem, id""",
        (linha["id"],),
    )


def salvar_extra(app, codigo, extra_id, nome, descricao, foto=None):
    """Cadastra (extra_id None) ou altera um item do conteúdo extra do livro.

    Devolve False se o livro não existe ou se o item não é dele. Levanta ValueError
    quando o nome está vazio, o texto passa do limite ou a foto não é JPG, PNG ou WEBP.
    """
    nome = (nome or "").strip()
    descricao = (descricao or "").strip() or None
    if not nome:
        raise ValueError("Nome do item: preencha este campo")
    if len(nome) > 200:
        raise ValueError("Nome do item: use no máximo 200 caracteres")
    if descricao and len(descricao) > 2000:
        raise ValueError("Descrição do item: use no máximo 2000 caracteres")

    extensao = None
    if foto is not None:
        foto, extensao = imagem.normalizar(foto)

    raiz = app.config["CAPAS_DIR"]
    temporario = None
    try:
        with app.extensions["db_pool_escrita"].connection() as conn:
            with conn.transaction():
                livro = conn.execute(
                    "SELECT id FROM livro WHERE codigo = %s AND NOT excluido", (codigo,)
                ).fetchone()
                if livro is None:
                    return False

                if extra_id is None:
                    item = conn.execute(
                        """INSERT INTO livro_extra (livro_id, nome, descricao, ordem)
                           VALUES (%s, %s, %s,
                                   COALESCE((SELECT max(ordem) + 1 FROM livro_extra
                                              WHERE livro_id = %s), 0))
                           RETURNING id, foto_arquivo""",
                        (livro["id"], nome, descricao, livro["id"]),
                    ).fetchone()
                else:
                    item = conn.execute(
                        """UPDATE livro_extra SET nome = %s, descricao = %s
                            WHERE id = %s AND livro_id = %s
                            RETURNING id, foto_arquivo""",
                        (nome, descricao, extra_id, livro["id"]),
                    ).fetchone()
                    if item is None:
                        return False

                anterior = item["foto_arquivo"]
                relativo = anterior
                destino = None
                if extensao is not None:
                    nome_arquivo = f"{codigo}-{item['id']}.{extensao}"
                    relativo = f"{PASTA_EXTRA}/{nome_arquivo}"
                    destino = os.path.join(raiz, PASTA_EXTRA, nome_arquivo)
                    temporario = destino + ".tmp"
                    os.makedirs(os.path.dirname(destino), exist_ok=True)
                    with open(temporario, "wb") as arquivo:
                        arquivo.write(foto)
                    conn.execute(
                        "UPDATE livro_extra SET foto_arquivo = %s WHERE id = %s",
                        (relativo, item["id"]),
                    )

            # Só depois do commit: põe o arquivo no lugar e descarta a foto antiga.
            if destino is not None:
                os.replace(temporario, destino)
                temporario = None
                if anterior and anterior != relativo:
                    antiga = os.path.join(raiz, anterior)
                    if os.path.exists(antiga):
                        os.remove(antiga)
        return True
    finally:
        if temporario and os.path.exists(temporario):
            os.remove(temporario)


def excluir_extra(app, codigo, extra_id):
    """Remove o item do conteúdo extra e a foto dele. False se o item não é deste livro."""
    with app.extensions["db_pool_escrita"].connection() as conn:
        linha = conn.execute(
            """DELETE FROM livro_extra x
                 USING livro l
                WHERE x.id = %s AND x.livro_id = l.id AND l.codigo = %s AND NOT l.excluido
                RETURNING x.foto_arquivo""",
            (extra_id, codigo),
        ).fetchone()
    if linha is None:
        return False
    if linha["foto_arquivo"]:
        caminho = os.path.join(app.config["CAPAS_DIR"], linha["foto_arquivo"])
        if os.path.exists(caminho):
            os.remove(caminho)
    return True

