# backend/importer/services.py
"""
Importação de quizzes a partir de planilha (.xlsx, .csv ou link do Google Sheets).

Uma linha = uma questão. Colunas (a ordem não importa, maiúsculas e
acentos são ignorados no cabeçalho):

    quiz            título do quiz (obrigatório; criado se não existir)
    categoria       nome da categoria (opcional; criada se não existir)
    pergunta        texto da questão (obrigatório)
    alternativa_a   ... alternativa_e   (mínimo 2 preenchidas, até 1000 caracteres)
    correta         letra da alternativa certa: A, B, C, D ou E
    explicacao      texto mostrado depois da resposta (opcional)
    ordem           número para ordenar as questões (opcional)
    imagem_url      imagem da questão (opcional): link http(s), link de
                    arquivo do Google Drive, ou o nome de um arquivo de
                    imagem enviado junto no .zip

Para enviar imagens do computador, junte a planilha e as imagens num .zip
e escreva na coluna imagem_url só o nome do arquivo (ex.: 4 getulio.jpg).

Questões que já existem no mesmo quiz (mesmo texto) são puladas, então a
mesma planilha pode ser enviada de novo sem duplicar nada.

Tudo roda numa transação: se qualquer linha tiver erro, nada é gravado.
Com dry_run=True só valida e devolve o resumo.
"""
import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field

import requests
from django.core.files.base import ContentFile
from django.db import transaction

from quiz.models import Category, Choice, Question, Quiz

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ZIP_BYTES = 40 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp")
MAX_ROWS = 2000
LETTERS = ["a", "b", "c", "d", "e"]
MAX_CHOICE_CHARS = Choice._meta.get_field("text").max_length

COLUMNS = [
    "quiz", "categoria", "pergunta",
    "alternativa_a", "alternativa_b", "alternativa_c", "alternativa_d", "alternativa_e",
    "correta", "explicacao", "ordem", "imagem_url",
]

# nomes alternativos aceitos no cabeçalho
ALIASES = {
    "titulo": "quiz", "titulo_do_quiz": "quiz",
    "category": "categoria",
    "questao": "pergunta", "enunciado": "pergunta", "question": "pergunta",
    "resposta": "correta", "resposta_correta": "correta", "gabarito": "correta",
    "explicacao_da_resposta": "explicacao",
    "imagem": "imagem_url", "url_imagem": "imagem_url",
    **{f"opcao_{l}": f"alternativa_{l}" for l in LETTERS},
    **{f"alternativa{l}": f"alternativa_{l}" for l in LETTERS},
    **{l: f"alternativa_{l}" for l in LETTERS},
}

GOOGLE_SHEETS_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)")
GOOGLE_DRIVE_FILE_RE = re.compile(
    r"drive\.google\.com/(?:file/d/|open\?id=|uc\?(?:[^#]*&)?id=)([a-zA-Z0-9_-]+)"
)


class ImportErrorMsg(Exception):
    """Erro que impede ler a planilha inteira (formato, tamanho, link...)."""


@dataclass
class ImportResult:
    dry_run: bool
    rows: int = 0
    quizzes_created: list = field(default_factory=list)
    categories_created: list = field(default_factory=list)
    questions_created: int = 0
    questions_skipped: int = 0
    errors: list = field(default_factory=list)  # [{"linha": 3, "erro": "..."}]

    def as_dict(self):
        return {
            "dry_run": self.dry_run,
            "ok": not self.errors,
            "linhas": self.rows,
            "quizzes_criados": self.quizzes_created,
            "categorias_criadas": self.categories_created,
            "questoes_criadas": self.questions_created,
            "questoes_puladas": self.questions_skipped,
            "erros": self.errors,
        }


# ------------------------------------------------------------------
# Leitura
# ------------------------------------------------------------------

def _normalize_header(value):
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
    return ALIASES.get(text, text)


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def read_rows_from_bytes(data, filename):
    """Devolve (cabeçalho, linhas) como listas de strings."""
    if len(data) > MAX_FILE_BYTES:
        raise ImportErrorMsg("Arquivo maior que 5 MB.")

    name = (filename or "").lower()
    if name.endswith(".xlsx") or data[:2] == b"PK":
        return _read_xlsx(data)
    if name.endswith(".csv") or name.endswith(".txt") or not name:
        return _read_csv(data)
    raise ImportErrorMsg("Formato não suportado. Envie .xlsx, .csv ou .zip.")


def _image_key(name):
    """Nome de arquivo comparável: sem pasta, sem diferença de maiúsculas/acentuação."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return unicodedata.normalize("NFC", base).strip().casefold()


def read_zip(data):
    """
    .zip com UMA planilha (.xlsx ou .csv) e as imagens das questões.
    Devolve (cabeçalho, linhas, imagens) com imagens = {nome: bytes}.
    """
    import zipfile

    if len(data) > MAX_ZIP_BYTES:
        raise ImportErrorMsg("Arquivo .zip maior que 40 MB.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportErrorMsg("Não foi possível abrir o .zip.")

    sheets, images = [], {}
    for info in zf.infolist():
        name = info.filename
        if info.is_dir() or "__MACOSX" in name or _image_key(name).startswith((".", "~$")):
            continue
        lower = name.lower()
        if lower.endswith((".xlsx", ".csv")):
            sheets.append(info)
        elif lower.endswith(IMAGE_EXTENSIONS):
            # o tamanho declarado é conferido antes de descompactar
            if info.file_size > MAX_IMAGE_BYTES:
                images[_image_key(name)] = None  # marcada como grande demais
            else:
                images[_image_key(name)] = info

    if len(sheets) != 1:
        raise ImportErrorMsg(
            "O .zip precisa ter exatamente uma planilha (.xlsx ou .csv); "
            f"encontrei {len(sheets)}."
        )
    sheet = sheets[0]
    if sheet.file_size > MAX_FILE_BYTES:
        raise ImportErrorMsg("Planilha maior que 5 MB.")
    header, rows = read_rows_from_bytes(zf.read(sheet), sheet.filename)

    loaded = {}
    for key, info in images.items():
        loaded[key] = None if info is None else zf.read(info)[: MAX_IMAGE_BYTES + 1]
    return header, rows, loaded


def _read_xlsx(data):
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ImportErrorMsg("Não foi possível abrir o .xlsx (arquivo corrompido?).")

    # usa a aba "questoes" se existir; senão, a primeira
    ws = wb.worksheets[0]
    for sheet in wb.worksheets:
        if _normalize_header(sheet.title) in ("questoes", "perguntas"):
            ws = sheet
            break

    rows = [[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)]
    wb.close()
    return _split_header(rows)


def _read_csv(data):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportErrorMsg("Não foi possível ler o CSV (codificação desconhecida).")

    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
    except csv.Error:
        dialect = csv.excel
    rows = [[_cell(v) for v in row] for row in csv.reader(io.StringIO(text), dialect)]
    return _split_header(rows)


def _split_header(rows):
    rows = [r for r in rows if any(c for c in r)]  # ignora linhas vazias
    if not rows:
        raise ImportErrorMsg("A planilha está vazia.")
    header = [_normalize_header(h) for h in rows[0]]
    missing = {"quiz", "pergunta", "correta"} - set(header)
    if missing:
        raise ImportErrorMsg(
            "Faltam colunas obrigatórias: " + ", ".join(sorted(missing))
            + ". Baixe o modelo da planilha para ver o formato."
        )
    body = rows[1:]
    if len(body) > MAX_ROWS:
        raise ImportErrorMsg(f"Máximo de {MAX_ROWS} linhas por importação.")
    return header, body


def fetch_google_sheet(url):
    """
    Baixa uma planilha do Google Sheets como .xlsx.
    A planilha precisa estar compartilhada como "qualquer pessoa com o link".
    """
    match = GOOGLE_SHEETS_RE.search(url or "")
    if not match:
        raise ImportErrorMsg("Link inválido. Use o link de uma planilha do Google Sheets.")
    export_url = f"https://docs.google.com/spreadsheets/d/{match.group(1)}/export?format=xlsx"
    try:
        resp = requests.get(export_url, timeout=20, allow_redirects=True)
    except requests.RequestException:
        raise ImportErrorMsg("Não foi possível baixar a planilha do Google.")
    if resp.status_code != 200 or resp.content[:2] != b"PK":
        raise ImportErrorMsg(
            "O Google não liberou a planilha. Compartilhe como "
            "\"Qualquer pessoa com o link: Leitor\" e tente de novo."
        )
    return resp.content


# ------------------------------------------------------------------
# Gravação
# ------------------------------------------------------------------

class _Rollback(Exception):
    pass


def import_rows(header, rows, dry_run=False, download_images=True, images=None):
    """images: {nome do arquivo: bytes} vindas de um .zip (opcional)."""
    result = ImportResult(dry_run=dry_run)
    result.rows = len(rows)

    try:
        with transaction.atomic():
            _import(header, rows, result, download_images and not dry_run, images or {})
            if dry_run or result.errors:
                raise _Rollback()
    except _Rollback:
        if not dry_run:
            # nada foi gravado
            result.questions_created = 0
            result.quizzes_created = []
            result.categories_created = []
    return result


def _import(header, rows, result, download_images, images):
    quizzes = {}
    categories = {}
    seen_in_file = set()
    pending_images = []

    for offset, raw in enumerate(rows):
        line = offset + 2  # +1 do cabeçalho, +1 porque planilha começa em 1
        row = {header[i]: raw[i] if i < len(raw) else "" for i in range(len(header))}

        quiz_title = row.get("quiz", "")
        text = row.get("pergunta", "")
        correct = row.get("correta", "").strip().lower()

        problems = []
        if not quiz_title:
            problems.append("coluna 'quiz' vazia")
        elif len(quiz_title) > 200:
            problems.append("título do quiz com mais de 200 caracteres")
        if not text:
            problems.append("coluna 'pergunta' vazia")

        choices = [(l, row.get(f"alternativa_{l}", "")) for l in LETTERS]
        choices = [(l, t) for l, t in choices if t]
        if len(choices) < 2:
            problems.append("precisa de pelo menos 2 alternativas")
        for l, t in choices:
            if len(t) > MAX_CHOICE_CHARS:
                problems.append(f"alternativa {l.upper()} com mais de {MAX_CHOICE_CHARS} caracteres")

        if correct not in LETTERS:
            problems.append("coluna 'correta' deve ser uma letra de A a E")
        elif correct not in {l for l, _ in choices}:
            problems.append(f"a alternativa correta ({correct.upper()}) está vazia")

        order = 0
        if row.get("ordem"):
            try:
                order = int(float(row["ordem"]))
                if order < 0:
                    raise ValueError
            except ValueError:
                problems.append("coluna 'ordem' deve ser um número inteiro positivo")

        image_url = row.get("imagem_url", "")
        image_file = None
        if image_url and not re.match(r"^https?://", image_url, re.I):
            # não é link: precisa ser o nome de uma imagem que veio no .zip
            key = _image_key(image_url)
            if not images:
                problems.append(
                    "imagem_url deve ser um link http(s); para usar arquivos do "
                    "computador, envie a planilha e as imagens juntas num .zip"
                )
            elif key not in images:
                problems.append(f"a imagem '{image_url}' não está no .zip")
            elif images[key] is None:
                problems.append(f"a imagem '{image_url}' tem mais de 5 MB")
            else:
                image_file = (image_url, images[key])

        category_name = row.get("categoria", "")
        if len(category_name) > 100:
            problems.append("categoria com mais de 100 caracteres")

        if problems:
            result.errors.append({"linha": line, "erro": "; ".join(problems)})
            continue

        key = (quiz_title.casefold(), text.strip().casefold())
        if key in seen_in_file:
            result.errors.append({"linha": line, "erro": "questão repetida dentro da planilha"})
            continue
        seen_in_file.add(key)

        # categoria
        category = None
        if category_name:
            ckey = category_name.casefold()
            if ckey not in categories:
                category = Category.objects.filter(name__iexact=category_name).first()
                if category is None:
                    category = Category.objects.create(name=category_name)
                    result.categories_created.append(category_name)
                categories[ckey] = category
            category = categories[ckey]

        # quiz
        qkey = quiz_title.casefold()
        if qkey not in quizzes:
            quiz = Quiz.objects.filter(title__iexact=quiz_title).first()
            if quiz is None:
                quiz = Quiz.objects.create(title=quiz_title, category=category)
                result.quizzes_created.append(quiz_title)
            elif category and quiz.category_id is None:
                quiz.category = category
                quiz.save(update_fields=["category"])
            quizzes[qkey] = quiz
        quiz = quizzes[qkey]

        # já existe? pula (reimportar não duplica)
        if quiz.questions.filter(text__iexact=text.strip()).exists():
            result.questions_skipped += 1
            continue

        question = Question.objects.create(
            quiz=quiz,
            text=text.strip(),
            explanation=row.get("explicacao", ""),
            order=order,
        )
        for position, (letter, choice_text) in enumerate(choices):
            Choice.objects.create(
                question=question,
                text=choice_text,
                is_correct=(letter == correct),
                order=position,
            )

        if image_file:
            # gravadas só no fim, se nenhuma linha tiver erro
            pending_images.append((question, *image_file))
        elif image_url and download_images:
            error = _attach_image(question, image_url)
            if error:
                result.errors.append({"linha": line, "erro": error})
                continue

        result.questions_created += 1

    if download_images and not result.errors:
        for question, filename, data in pending_images:
            _save_image(question, filename, data)


def _save_image(question, filename, data):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    ext = {"jpeg": "jpg"}.get(ext, ext)
    question.image.save(f"questao_{question.pk}.{ext}", ContentFile(data), save=True)


def drive_direct_url(url):
    """Link de arquivo do Google Drive -> link de download direto."""
    match = GOOGLE_DRIVE_FILE_RE.search(url)
    if match:
        return f"https://drive.google.com/uc?export=download&id={match.group(1)}"
    return url


def _attach_image(question, url):
    url = drive_direct_url(url)
    try:
        with requests.get(url, timeout=15, stream=True) as resp:
            if resp.status_code != 200:
                return f"não foi possível baixar a imagem (HTTP {resp.status_code})"
            content_type = resp.headers.get("Content-Type", "")
            if not content_type.startswith("image/"):
                if "drive.google.com" in url:
                    return ("o Google Drive não liberou a imagem: compartilhe o arquivo "
                            "como 'Qualquer pessoa com o link'")
                return "o link da imagem não aponta para uma imagem"
            data = b""
            for chunk in resp.iter_content(64 * 1024):
                data += chunk
                if len(data) > MAX_IMAGE_BYTES:
                    return "imagem maior que 5 MB"
    except requests.RequestException:
        return "não foi possível baixar a imagem"

    ext = content_type.split("/")[-1].split(";")[0].replace("jpeg", "jpg")[:5] or "jpg"
    question.image.save(f"questao_{question.pk}.{ext}", ContentFile(data), save=True)
    return None


# ------------------------------------------------------------------
# Modelo da planilha
# ------------------------------------------------------------------

EXAMPLE_ROWS = [
    ["Exemplo: História da FEB", "História", "Em que ano a FEB embarcou para a Itália?",
     "1942", "1944", "1945", "1939", "", "B",
     "O primeiro escalão partiu do Rio de Janeiro em julho de 1944.", "1", ""],
    ["Exemplo: História da FEB", "História", "Que frase virou símbolo da FEB?",
     "A cobra vai fumar", "Ordem e progresso", "Avante, Brasil", "", "", "A",
     "", "2", ""],
]


def build_template_xlsx():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "questoes"
    ws.append(COLUMNS)
    for row in EXAMPLE_ROWS:
        ws.append(row)

    bold = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="4F46E5")
    for cell in ws[1]:
        cell.font = bold
        cell.fill = fill
    widths = [28, 16, 50, 22, 22, 22, 22, 22, 9, 45, 7, 35]
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(ord("A") + i)].width = w
    ws.freeze_panes = "A2"

    dv = DataValidation(type="list", formula1='"A,B,C,D,E"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add("I2:I2000")

    help_ws = wb.create_sheet("instrucoes")
    for line in [
        ["Como preencher"],
        ["Uma linha por questão. Não mude os nomes das colunas da aba 'questoes'."],
        ["quiz: título do quiz. Se não existir, é criado."],
        ["categoria: opcional. Se não existir, é criada."],
        ["alternativa_a ... alternativa_e: preencha pelo menos duas."],
        ["correta: letra da alternativa certa (A a E)."],
        ["explicacao, ordem, imagem_url: opcionais."],
        ["imagem_url: link http(s), link de arquivo do Google Drive (compartilhado como"],
        ["  'Qualquer pessoa com o link') ou o nome do arquivo, se as imagens forem enviadas"],
        ["  junto com a planilha num .zip."],
        ["Questões que já existem no mesmo quiz são puladas (pode reenviar a planilha)."],
        ["Apague as linhas de exemplo antes de importar."],
    ]:
        help_ws.append(line)
    help_ws["A1"].font = Font(bold=True, size=13)
    help_ws.column_dimensions["A"].width = 90

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
