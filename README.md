# Catálogo web

Página pública (sem login) que lê um catálogo pessoal no PostgreSQL e mostra livros, gibis e vinis em grade de capas, paginada. Clicar numa capa abre um popup com os dados do item.

## Stack

- **Python 3.12** e **Flask 3** (padrão mais usado para apps pequenos em Python)
- **psycopg 3** com **psycopg-pool** (driver oficial do PostgreSQL para Python e pool de conexões)
- **Jinja2** para as páginas no servidor, sem framework de front-end
- JavaScript puro para o popup, usando `<dialog>` nativo

Estrutura:

```
app/
  __init__.py     fábrica do app (create_app) e configuração
  db.py           pool de conexões e helpers de consulta
  catalogo.py     consultas SQL por tipo, paginação e formatação do popup
  routes.py       rotas: abas, paginação, API do popup e capas
  templates/      base.html e lista.html
  static/         css/style.css e js/app.js
db/
  schema.sql      esquema do banco (só estrutura, sem dados)
setup_db.py       aplica o esquema no banco configurado
run.py            ponto de entrada do servidor
dados/capas/      cópia local das capas (fica fora do git)
```

## Instalação

1. Crie o `.env` a partir do exemplo e preencha a senha do banco:

   ```powershell
   Copy-Item .env.example .env
   ```

   O `.env` não vai para o git. Ele guarda a `DATABASE_URL` com usuário e senha.

2. Crie o ambiente virtual e instale as dependências:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Aplique o esquema no banco. O comando cria as tabelas no schema da `DATABASE_URL` e não apaga nada. Se a tabela `livro` já existir, ele não faz alterações:

   ```powershell
   .\.venv\Scripts\python.exe setup_db.py
   ```

   Antes disso, o banco e o usuário precisam existir e o usuário precisa ter permissão para criar tabelas. O esquema não inclui dados. Para trazer um catálogo existente, restaure os dados separadamente.

4. Suba o servidor:

   ```powershell
   .\.venv\Scripts\python.exe run.py
   ```

5. Abra http://127.0.0.1:5000

## Banco de dados

- **Schema:** `db/schema.sql` foi gerado com `pg_dump --schema-only`. Para atualizá-lo depois de mudar o banco, gere o dump de novo e remova a linha `SELECT pg_catalog.set_config('search_path', '', false);`, que zera o `search_path` e impede o `setup_db.py` de criar as tabelas.
- **Migrações:** `db/migracoes/` tem as alterações de estrutura para bancos que já existem. O `setup_db.py` só aplica o esquema em banco vazio, então em um banco existente rode a migração à mão, uma vez, na ordem dos números (por exemplo `psql "$DATABASE_URL" -f db/migracoes/002_faixas_lp.sql`). Os arquivos usam `IF NOT EXISTS` e podem ser reaplicados.
- **Schema de destino:** o script usa o `search_path` da `DATABASE_URL`. Sem o parâmetro `options`, o schema é `public`. Para usar outro schema, como em uma cópia de teste, adicione `?options=-csearch_path%3Dnome_do_schema`.
- **Capas:** ficam em `CAPAS_DIR` (padrão `dados/capas`), com caminhos relativos como `livro/L0049.jpg`, iguais aos gravados na coluna `capa_arquivo`. Para usar as capas de um servidor, aponte `CAPAS_DIR` para a pasta delas. As capas não vão para o git.

## Deploy no um1 (Jenkins + systemd)

O job `catalogo-web` no Jenkins do um1 lê o `Jenkinsfile` deste repositório, verifica o código e chama `/opt/catalogo-web/deploy-catalogo-web.sh`. O script instala o app em `/opt/catalogo-web`, aplica o esquema se preciso e reinicia o serviço `catalogo-web`.

- **Porta:** 8092, liberada no UFW só para a rede local (`192.168.0.0/24`).
- **Usuário do serviço:** `catalogo-web` (sistema, sem login).
- **Configuração:** `/etc/catalogo-web/catalogo-web.env`, com `DATABASE_URL` e `CAPAS_DIR`. Esse arquivo fica só no servidor, com dono `root` e permissão `0640`. Não vai para o git.
- **Banco:** o serviço usa um usuário só de leitura. Para instalar em um banco vazio, use um usuário com permissão para criar tabelas, temporariamente, na `DATABASE_URL`.
- **Script de deploy:** a cópia em `deploy/` serve de referência. O que roda como root é o arquivo em `/opt/catalogo-web/`, que só o root altera.

Logs: `journalctl -u catalogo-web -f`.

## Endpoints

| Rota | O que faz |
|---|---|
| `/` | redireciona para `/livros` |
| `/livros`, `/gibis`, `/vinil` | aba com a grade de capas paginada (`?pagina=N`), filtros opcionais e ordenação (`?ordem=`) |

Ordenação (`ordem`), por aba: `codigo` (padrão), `titulo`, `autor` (autor, equipe ou artista), `editora` (livros e gibis) ou `gravadora` (vinil), `ano_asc` e `ano_desc`. Valor desconhecido cai no padrão.

Filtros aceitos (todos combináveis; a busca de texto usa `ILIKE`, então ignora maiúsculas, mas não acentos):

| Parâmetro | Aba | O que filtra |
|---|---|---|
| `q` | todas | título, código, ISBN e nome de autor, artista ou equipe |
| `ano_de`, `ano_ate` | todas | faixa de ano de publicação |
| `genero` | livros, gibis, vinil | gênero |
| `editora` | livros, gibis | editora |
| `clube` | livros, gibis | clube do livro pelo nome cadastrado (ex.: `Clube Rio Norte`), sem diferença de maiúsculas |
| `encadernacao` | livros | encadernação (sem diferença de maiúsculas) |
| `categoria` | gibis | categoria (Gibi, Graphic Novel, Mangá) |
| `gravadora` | vinil | gravadora |
| `/api/<tipo>/<codigo>` | JSON com os dados do item, usado pelo popup |
| `/capas/<arquivo>` | serve as imagens de capa |

## Edição manual e login

Cada livro, gibi e vinil tem um link "Editar campos" no popup. A edição mexe nos campos próprios do item (título, editora, ISBN, preço, observações etc.). Nos livros, o campo Autor(es) aceita vários nomes separados por vírgula. Gêneros e faixas ainda não são editados por aqui. Editora, estante e gravadora são informadas pelo nome: se o nome não existir, é cadastrado.

Nos gibis, cada número de uma série é um **item do acervo**, com código, capa e ISBN próprios. No formulário, a caixa **Série** marca o item como parte de uma série; **Nome da série** (ex.: `Bakuman`) e **Número da série** dizem qual número é, e a lista mostra `nº N` sob o título. O controle antigo de série fechada (marcar números, capa por número e ISBN por número) saiu do sistema. Em bancos que já existem, aplique `db/migracoes/020_gibi_serie_individual.sql`: ele cria `serie`, `nome_serie` e `numero_serie`, converte cada número marcado em um gibi individual (o registro antigo vira o primeiro número, com o mesmo código e QR code; os demais recebem o próximo código da mesma letra, ex.: `M0002`) e remove `serie_fechada`, `serie_total`, `serie_completa` e a tabela `gibi_serie_item`. As capas continuam nos mesmos arquivos, em `CAPAS_DIR/gibi/serie/`.

A edição fica **desligada** até que todas estas variáveis estejam no `.env` (ou no arquivo de configuração do servidor):

- `DATABASE_URL_ESCRITA`: conexão do usuário `catalogo_escrita`, que só tem escrita nas colunas editáveis (`db/migracoes/003_permissoes_escrita.sql`).
- `CATALOGO_ADMIN_USUARIO`: nome do usuário que entra.
- `CATALOGO_ADMIN_SENHA_HASH`: hash da senha, não a senha em si. Gere com:
  ```powershell
  .\.venv\Scripts\python.exe -c "from werkzeug.security import generate_password_hash as g; print(g('SUA_SENHA'))"
  ```
- `CATALOGO_SECRET_KEY`: texto longo e aleatório, fixo. Com ele vazio, a edição não liga, porque sem chave fixa o login falha entre os processos do gunicorn.

No cadastro de livro, gibi, vinil ou álbum novo, ao escolher uma foto em **Tirar foto** ou **Escolher da galeria**, a busca começa sozinha: lê a foto da capa, da contracapa ou da lombada com a DeepSeek (modelo `deepseek-flash`) e procura o item na web: para livros, na Amazon, no Google Books e na Open Library; para gibis, na Amazon, na Panini e no Mercado Livre; para vinis, no Discogs e na Amazon; para álbuns, na Panini, na Amazon e no Mercado Livre. O formulário é preenchido e você escolhe a capa; a capa da internet é baixada ao cadastrar (só de hosts conhecidos, em JPG, PNG ou WEBP). No celular, **Tirar foto** abre a câmera. No computador, **Usar webcam** mostra a imagem da câmera dentro do site e tira a foto dali; a webcam só funciona em endereço seguro (https ou localhost), porque o navegador bloqueia a câmera em http. Em http, **Tirar foto** e **Escolher da galeria** abrem a janela para escolher o arquivo. Precisa de `DEEPSEEK_API_KEY` no `.env` local e em `/etc/catalogo-web/catalogo-web.env` no um1. Sem a chave, a busca fica desligada. A busca na Amazon lê a página pública de resultados, sem API oficial: se a Amazon recusar o acesso, as outras fontes continuam funcionando.

Na página "Editar campos" também dá para trocar a capa: arrastando o arquivo para a área, clicando nela ou colando uma imagem com Ctrl+V. Aceita JPG, PNG e WEBP. A capa vai para `CAPAS_DIR` (`livro/`, `gibi/` ou `lp/`), então a pasta precisa ser gravável pelo serviço.

Nos livros, a caixa **Tem conteúdo extra** marca o item no popup e o botão **Gerenciar conteúdo extra** cadastra pôster, marcadores, agendas, minilivros e afins. Cada item tem nome, descrição e uma foto opcional (JPG, PNG ou WEBP), que entra arrastando o arquivo para a área tracejada do item, clicando nela ou colando com Ctrl+V; a foto é gravada ao clicar em **Salvar item** e fica guardada em `CAPAS_DIR/extras/livro/<codigo>-<id>.<ext>`. O visitante vê os itens no botão **Ver conteúdo extra** da página do livro e do popup. Em bancos que já existem, aplique antes `db/migracoes/019_livro_conteudo_extra.sql`.

Cada exemplar pode ser marcado como **Autografado**, nos quatro tipos do acervo (livros, gibis, vinis e álbuns de figurinhas): a caixa aparece no formulário de cadastro e no de edição. O popup mostra `Autografado: Sim` só quando a caixa está marcada (item sem autógrafo não repete "Não", como acontece com o conteúdo extra) e a lista mostra um selo **Autografado** sob o título. Em bancos que já existem, aplique `db/migracoes/021_autografado.sql`.

Nos álbuns de figurinhas, o campo **Ano da Copa do Mundo** (2022 ou 2026) diz que o álbum segue a numeração da Panini por sigla e número (ex.: `BRA1`, `FWC19`, `CC3`). O total de figurinhas e as seções vêm da edição, em `app/copa.py`: 670 no álbum do Catar 2022 e 994 no de 2026 (página inicial `00` e `FWC1`–`FWC8`, 48 seleções de 20 figurinhas, `FWC9`–`FWC19` do FIFA World Cup History e `CC1`–`CC14` da Coca-Cola). Com o campo em branco, o álbum usa a grade numérica comum. Em bancos que já existem, aplique `db/migracoes/023_album_copa_ano.sql`; a `022_album_copa_mundo.sql` criou a coluna antiga `copa_mundo`, que continua sincronizada pelo aplicativo.

Depois do login, o link "Alterar senha" troca a senha. A nova senha fica guardada no banco, na tabela `admin_senha`, e passa a valer no lugar de `CATALOGO_ADMIN_SENHA_HASH`.

Migrações da edição, em ordem, a aplicar uma vez em cada banco: `003_permissoes_escrita.sql`, `004_senha_admin.sql` e `005_permissao_capa.sql`. O papel `catalogo_escrita` precisa existir antes.

Sem essas variáveis, o site continua só de leitura e a página "Entrar" avisa que a edição não está configurada. A sessão dura 8 horas. Cada senha errada espera 1 segundo. Os formulários têm token contra pedidos forjados.

O site roda em HTTP na rede local, então a senha trafega sem criptografia. Não publique esta porta fora da rede sem HTTPS na frente.

Testes da edição (rodam no banco do `.env`, com um registro temporário T9999 que é removido no fim):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

## Ajustes

- Itens por página: `ITENS_POR_PAGINA` em `app/__init__.py` (padrão 24).
- Campos do popup e seus rótulos: `CAMPOS_POPUP` em `app/catalogo.py`.
- Estrutura dos álbuns de Copa (seções, siglas e total de cada edição): `app/copa.py`.
- Texto que aparece sob a capa (sinopse nos livros e gibis, observações no vinil e no álbum): `SINOPSE` em `app/catalogo.py`. Ele sai da lista de campos do popup para não aparecer duas vezes.
- Tema claro e escuro: variáveis CSS em `app/static/css/style.css`.

## Observações

- Não há autenticação. A página é só de leitura. Ao publicar fora da rede local, coloque o app atrás de um proxy (nginx) com controle de acesso.
- A senha do banco fica só no `.env`, que está no `.gitignore`.
