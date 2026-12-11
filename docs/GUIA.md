# Guia: rodar, login, importação por planilha e deploy

Este guia cobre o que foi acrescentado no projeto:

- login de usuários cadastrados (usuário/email + senha, e opcionalmente com Google);
- importação de quizzes por planilha (.xlsx, .csv ou link do Google Sheets), só para admin logado;
- ambiente completo com Docker;
- deploy com banco MySQL gratuito na nuvem (TiDB Cloud) + Render + Vercel.

Sumário

1. [Rodar sem Docker](#1-rodar-sem-docker)
2. [Rodar com Docker](#2-rodar-com-docker)
3. [Usuários e login](#3-usuários-e-login)
4. [Login com Google (opcional)](#4-login-com-google-opcional)
5. [Importar quizzes por planilha](#5-importar-quizzes-por-planilha)
6. [Deploy: banco MySQL gratuito (TiDB Cloud)](#6-deploy-banco-mysql-gratuito-tidb-cloud)
7. [Deploy: backend no Render](#7-deploy-backend-no-render)
8. [Deploy: frontend na Vercel](#8-deploy-frontend-na-vercel)
9. [Problemas comuns](#9-problemas-comuns)

---

## 1. Rodar sem Docker

Exemplo para Ubuntu/Debian. Os detalhes de cada variável estão no `README.md`.

```bash
# dependências do sistema
sudo apt install mysql-server pkg-config default-libmysqlclient-dev build-essential python3-dev
pipx install poetry            # ou: pip install --user poetry

# banco local
sudo mysql -e "CREATE DATABASE quiz_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'quiz'@'localhost' IDENTIFIED BY 'quiz';
GRANT ALL PRIVILEGES ON quiz_db.* TO 'quiz'@'localhost';
GRANT ALL PRIVILEGES ON test_quiz_db.* TO 'quiz'@'localhost';
FLUSH PRIVILEGES;"
```

Terminal 1, backend:

```bash
cd backend
cp .env.example .env           # preencha SECRET_KEY, DB_USER=quiz, DB_PASSWORD=quiz
poetry install --no-root
poetry run python manage.py migrate
poetry run python manage.py createsuperuser
poetry run python manage.py runserver
```

Terminal 2, frontend:

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

- Site: http://localhost:5173
- API: http://localhost:8000/api/
- Painel admin: http://localhost:8000/admin/

Testes do backend (quiz, login e importação):

```bash
cd backend
poetry run python manage.py test
```

---

## 2. Rodar com Docker

Precisa do Docker Desktop (Windows/macOS) ou Docker Engine + plugin compose (Linux).
Na raiz do repositório:

```bash
docker compose up --build
```

Sobe três containers:

| Serviço | O que é | Endereço |
|---|---|---|
| `db` | MySQL 8.4 com o banco `quiz_db` | `localhost:3307` (usuário `quiz`, senha `quiz`) |
| `backend` | Django com recarga automática | http://localhost:8000 |
| `frontend` | Vite com recarga automática | http://localhost:5173 |

Na primeira vez o backend roda as migrations e cria o admin `admin` com senha `admin12345`
(só para desenvolvimento). O código das pastas é montado nos containers: salvou, recarregou.

Comandos úteis:

```bash
docker compose logs -f backend                        # ver logs
docker compose exec backend python manage.py test     # testes
docker compose exec backend python manage.py createsuperuser
docker compose down                                   # parar
docker compose down -v                                # parar e APAGAR o banco
```

Para testar o login com Google no Docker, crie um arquivo `.env` na raiz (ao lado do
`docker-compose.yml`) com `GOOGLE_CLIENT_ID=...` e `GOOGLE_CLIENT_SECRET=...`.

O Docker é só para desenvolvimento. No Render o deploy continua sendo o nativo de Python.

---

## 3. Usuários e login

Os usuários são os do próprio Django. Não há cadastro aberto: quem cadastra é o admin.

**Cadastrar alguém:** http://localhost:8000/admin/ (ou `https://<backend>/admin/` em produção) →
*Usuários* → *Adicionar usuário*. Defina usuário e senha, salve e, na tela seguinte, preencha o
**email** (obrigatório para quem vai entrar com Google) e o nome.

- Marque **"Membro da equipe"** (`is_staff`) para a pessoa poder importar planilhas.
- Desmarque **"Ativo"** para bloquear o acesso sem apagar a conta.

**Como funciona no site:**

- Botão **Entrar** no topo da página inicial. Aceita o nome de usuário ou o email.
- Quem está logado joga com o próprio nome já preenchido (pode trocar) e a sessão fica ligada
  ao usuário no admin.
- O login é **opcional** por padrão: quem não entra continua jogando como antes. Para exigir
  login, defina `QUIZ_REQUIRE_LOGIN=True` no backend. A lista de quizzes e o ranking continuam
  públicos; só abrir e jogar um quiz pede login.
- 10 tentativas de senha por minuto por IP; depois disso o servidor responde "Muitas tentativas".

Rotas novas da API:

| Rota | Para quê |
|---|---|
| `GET /api/auth/config/` | se o Google está ligado e se o login é obrigatório |
| `POST /api/auth/login/` | `{username, password}` → `{user, access, refresh}` |
| `POST /api/auth/refresh/` | `{refresh}` → novo `access` |
| `GET /api/auth/me/` | dados de quem está logado |
| `GET /api/auth/google/` | começa o login com Google |
| `POST /api/admin/importar/` | importação de planilha (admin) |
| `GET /api/admin/modelo-planilha/` | baixa o modelo .xlsx (admin) |

---

## 4. Login com Google (opcional)

Não precisa de servidor do Google nem de cobrança: só de um **ID de cliente OAuth**, criado de
graça no Google Cloud Console. O backend faz a troca com o Google; o frontend só redireciona.

Regra: **só entra quem já está cadastrado** com o mesmo email da conta Google. Se quiser que
qualquer conta Google vire usuário comum automaticamente, use `GOOGLE_AUTO_CREATE_USERS=True`.

### 4.1 Criar as credenciais

1. Acesse https://console.cloud.google.com/ e crie um projeto (ex.: `quiz-feb`).
2. Menu → **APIs e serviços → Tela de consentimento OAuth** (no console novo aparece como
   **Google Auth Platform**). Clique em **Começar** e preencha:
   - Nome do app (ex.: *Quiz do Museu Virtual da FEB*; não use "Google" no nome);
   - Email de suporte;
   - Público: **Externo**;
   - Email de contato do desenvolvedor.
3. Em **Público** (*Audience*): enquanto o app estiver "Em teste", só os emails listados em
   *Usuários de teste* conseguem entrar. Para liberar para todos, clique em **Publicar app**.
   Como o app pede só `openid`, `email` e `profile` (escopos não sensíveis), não é preciso
   passar pela verificação do Google.
4. Em **Clientes** (*Clients*) → **Criar cliente**:
   - Tipo: **Aplicativo da Web**;
   - **URIs de redirecionamento autorizados**, adicione as duas:
     ```
     http://localhost:8000/api/auth/google/callback/
     https://quiz-lz8r.onrender.com/api/auth/google/callback/
     ```
     (troque pelo endereço real do seu backend; a barra no final importa);
   - "Origens JavaScript autorizadas" pode ficar vazio.
5. Copie o **ID do cliente** e a **Chave secreta do cliente**. A chave secreta só aparece por
   completo nessa hora: guarde em lugar seguro.

### 4.2 Configurar o backend

Local (`backend/.env`):

```env
GOOGLE_CLIENT_ID=1234567890-xxxx.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=GOCSPX-xxxxxxxx
GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback/
```

Produção (Render → Environment): as mesmas, com
`GOOGLE_REDIRECT_URI=https://<seu-backend>.onrender.com/api/auth/google/callback/`.

Com as duas primeiras preenchidas, o botão **Entrar com Google** aparece sozinho na tela de login.

O caminho do login: site → `/api/auth/google/` → Google → `/api/auth/google/callback/` →
volta para `FRONTEND_URL` com os tokens no fragmento (`#access=...`), que o site lê e limpa da
barra de endereço. Por isso `FRONTEND_URL` precisa ser o endereço exato do site.

---

## 5. Importar quizzes por planilha

Só para usuários com **"Membro da equipe"** marcado. Depois de entrar, aparece o botão
**📥 Importar planilha** na página inicial.

1. Clique em **Baixar modelo (.xlsx)** e preencha a aba `questoes` (apague as linhas de exemplo).
2. Escolha o arquivo (.xlsx, .csv ou **.zip**) **ou** cole o link de uma planilha do Google Sheets.
   No Google Sheets, compartilhe como **"Qualquer pessoa com o link: Leitor"**.
3. Clique em **Validar**: confere tudo sem gravar e mostra o que seria criado ou os erros por linha.
4. Clique em **Importar**.

Formato (uma linha por questão; maiúsculas e acentos no cabeçalho não importam):

| Coluna | Obrigatória | Observação |
|---|---|---|
| `quiz` | sim | título do quiz; se não existir, é criado |
| `categoria` | não | se não existir, é criada |
| `pergunta` | sim | texto da questão |
| `alternativa_a` … `alternativa_e` | pelo menos 2 | até 1000 caracteres cada |
| `correta` | sim | letra: A, B, C, D ou E |
| `explicacao` | não | aparece depois da resposta |
| `ordem` | não | número inteiro |
| `imagem_url` | não | link http(s) de uma imagem, link de arquivo do Google Drive, ou o nome do arquivo de imagem enviado no .zip; a imagem é guardada no Cloudinary em produção |

**Imagens do computador:** ponha a planilha e as imagens num .zip (pode ter pastas dentro) e
escreva em `imagem_url` só o nome do arquivo, por exemplo `q1_04.jpg`. O .zip precisa ter uma
única planilha. Limite de 40 MB por .zip e 5 MB por imagem.

**Imagens no Google Drive:** cole o link do arquivo (`https://drive.google.com/file/d/.../view`)
em `imagem_url`. O arquivo precisa estar compartilhado como "Qualquer pessoa com o link".

Regras:

- **Tudo ou nada:** se qualquer linha tiver erro, nada é gravado e a tela lista as linhas a corrigir.
- **Sem duplicar:** questão com o mesmo texto no mesmo quiz é pulada. Dá para reenviar a planilha
  depois de acrescentar linhas novas.
- CSV com `;` ou `,`, salvo em UTF-8 ou pelo Excel (Windows-1252): os dois funcionam.
- Limites: 5 MB por planilha, 40 MB por .zip, 2000 linhas, 5 MB por imagem.
- Texto mostrado em linhas separadas: uma quebra de linha dentro da célula (Alt+Enter no Excel)
  aparece como quebra de linha no site, útil para separar contexto, pergunta e "Dica:".

Também dá para chamar a API direto:

```bash
curl -X POST https://<backend>/api/admin/importar/ \
  -H "Authorization: Bearer <access token de um admin>" \
  -F file=@questoes.xlsx -F dry_run=true
```

---

## 6. Deploy: banco MySQL gratuito (TiDB Cloud)

**Por que TiDB:** o plano gratuito de MySQL da Aiven foi encerrado (não cria mais serviços
desde 06/11/2026 e desliga os existentes em 21/12/2026). O **TiDB Cloud Starter** é compatível
com MySQL, gratuito sem prazo e não pede cartão: cada instância tem por mês 5 GiB de dados e
50 milhões de Request Units. Se a cota do mês acabar, o banco fica mais lento (limitado) até o
mês seguinte; sem cartão cadastrado não há cobrança. Para um quiz, isso sobra.

O projeto já tem suporte: `DB_ENGINE=tidb` usa o backend
[django-tidb](https://github.com/pingcap/django-tidb) (o recomendado pela PingCAP para Django)
e liga a conexão criptografada (TLS), que o TiDB exige.

### 6.1 Criar o banco

1. Crie a conta em https://tidbcloud.com/ (dá para entrar com Google ou GitHub).
2. **Create Cluster** (ou *Create Instance*) → plano **Starter** (free).
3. Região: escolha a mais próxima da região do seu serviço no Render (o Render mostra a região
   na página do serviço; o padrão é Oregon → AWS `us-west-2`). Dê um nome e crie.
4. Na página do cluster, clique em **Connect**:
   - *Connect With*: **General** (ou *Django*, se aparecer);
   - clique em **Generate Password** e **copie a senha** (só aparece uma vez);
   - anote **HOST** (algo como `gateway01.us-west-2.prod.aws.tidbcloud.com`), **PORT** (`4000`)
     e **USERNAME** (algo como `2abcXYZ.root`, com o prefixo e o ponto).
5. Abra **SQL Editor** (no menu do cluster) e rode:
   ```sql
   CREATE DATABASE quiz_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```

O acesso pela internet pública já vem liberado (com senha + TLS), então o Render conecta direto.

### 6.2 Testar a conexão do seu computador (opcional, recomendado)

No `backend/.env` local, troque temporariamente o bloco do banco por:

```env
DB_ENGINE=tidb
DB_NAME=quiz_db
DB_USER=2abcXYZ.root
DB_PASSWORD=a-senha-gerada
DB_HOST=gateway01.us-west-2.prod.aws.tidbcloud.com
DB_PORT=4000
```

```bash
poetry run python manage.py migrate     # cria as tabelas no TiDB
poetry run python manage.py createsuperuser
```

Se der erro de certificado no Windows/macOS, aponte `DB_SSL_CA` para o arquivo de certificados
do sistema (no macOS: `/etc/ssl/cert.pem`). No Ubuntu, Render e Docker o padrão já funciona.

### 6.3 Levar os dados que já existem

Se já há quizzes cadastrados no banco atual, exporte e importe com o Django
(funciona entre PostgreSQL, MySQL e TiDB):

```bash
# 1) .env apontando para o banco ATUAL
poetry run python manage.py dumpdata --natural-foreign --natural-primary \
  -e contenttypes -e auth.permission -e admin.logentry -e sessions --indent 2 > dados.json

# 2) .env apontando para o TiDB
poetry run python manage.py migrate
poetry run python manage.py loaddata dados.json
```

As imagens das questões ficam no Cloudinary, não no banco, então não precisam ser copiadas.

### Alternativa: Clever Cloud (MySQL de verdade, bem pequeno)

O plano **DEV** do Clever Cloud é MySQL 8 gratuito, mas com 10 MB de espaço, no máximo
5 conexões e sem backup. Serve para um quiz pequeno (as imagens não ocupam o banco).
Crie um add-on MySQL plano DEV em https://console.clever-cloud.com/ e use:

```env
DB_ENGINE=mysql
DATABASE_URL=mysql://USUARIO:SENHA@HOST:PORTA/NOME_DO_BANCO
DB_CONN_MAX_AGE=0
```

`DB_CONN_MAX_AGE=0` fecha a conexão a cada requisição, para não estourar o limite de 5.

---

## 7. Deploy: backend no Render

O serviço já existe; só mudam as variáveis.

1. Faça merge desta branch na `main` (ou aponte o Render para a branch).
2. Render → seu Web Service → **Environment**. Ajuste/acrescente:

   | Variável | Valor |
   |---|---|
   | `DB_ENGINE` | `tidb` |
   | `DATABASE_URL` | `mysql://2abcXYZ.root:SENHA@gateway01.us-west-2.prod.aws.tidbcloud.com:4000/quiz_db` |
   | `GOOGLE_CLIENT_ID` | (se for usar Google) |
   | `GOOGLE_CLIENT_SECRET` | (se for usar Google) |
   | `GOOGLE_REDIRECT_URI` | `https://<seu-backend>.onrender.com/api/auth/google/callback/` |
   | `FRONTEND_URL` | endereço de produção do site na Vercel, com `https://` e sem `/` no final |
   | `QUIZ_REQUIRE_LOGIN` | `False` (ou `True` para exigir login) |

   Se a senha do TiDB tiver caracteres especiais (`@`, `:`, `/`, `#`, `%`), a URL quebra.
   Nesse caso, apague `DATABASE_URL` e use `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`,
   `DB_PORT=4000` separadas.

3. **Build Command** e **Start Command** continuam os mesmos do `README.md`. O build já roda
   `migrate` (cria as tabelas no TiDB) e o `createsuperuser --noinput` (com as variáveis
   `DJANGO_SUPERUSER_*`).
4. **Manual Deploy → Deploy latest commit** e acompanhe os logs. No fim deve aparecer
   `Applying quiz.0004_quizsession_user... OK`.
5. Teste: `https://<seu-backend>.onrender.com/api/auth/config/` deve responder um JSON.

No plano gratuito do Render o serviço "dorme" depois de um tempo sem acesso; a primeira visita
depois disso demora para responder. É do Render, não do banco.

---

## 8. Deploy: frontend na Vercel

Nenhuma variável nova. Depois do merge, a Vercel faz o deploy sozinha (ou **Redeploy**).

Confira só que:

- `VITE_API_URL` aponta para `https://<seu-backend>.onrender.com/api`;
- o endereço de produção da Vercel está em `FRONTEND_URL`, `CORS_ALLOWED_ORIGINS` e
  `CSRF_TRUSTED_ORIGINS` no Render. Os links de *preview* da Vercel mudam a cada deploy; o
  login com Google sempre volta para o `FRONTEND_URL`.

---

## 9. Problemas comuns

| Sintoma | Causa provável |
|---|---|
| Google mostra `redirect_uri_mismatch` | `GOOGLE_REDIRECT_URI` diferente da URI cadastrada no Google (confira https e a `/` final) |
| Google mostra "acesso bloqueado / app em teste" | app ainda "Em teste": publique ou adicione o email em *Usuários de teste* |
| "O email … não está cadastrado" | crie o usuário no admin com esse email, ou ligue `GOOGLE_AUTO_CREATE_USERS` |
| "Sessão de login expirada" | o login demorou mais de 10 min, ou o navegador bloqueou o cookie do backend; tente de novo |
| Botão do Google não aparece | `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` vazios no backend |
| Botão "Importar planilha" não aparece | o usuário não tem "Membro da equipe" marcado (saia e entre de novo depois de marcar) |
| `SSL connection error: certificate verify failed` | `DB_SSL_CA` não aponta para os certificados do sistema |
| `SSL is required but the server doesn't support it` | `DB_SSL=True` num MySQL local sem TLS; tire o `DB_SSL` |
| `DATABASE_URL não é de tidb` | URL começa com algo diferente de `mysql://` |
| `Connection limit exceeded` / `Too many connections` | banco com poucas conexões; use `DB_CONN_MAX_AGE=0` |
