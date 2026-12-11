"""
Testes da importação por planilha:  python manage.py test importer
"""
import io
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook, load_workbook
from rest_framework.test import APIClient

from quiz.models import Category, Choice, Question, Quiz

from .services import COLUMNS, build_template_xlsx

User = get_user_model()

URL = "/api/admin/importar/"


def xlsx(rows, header=COLUMNS):
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile("q.xlsx", buf.getvalue())


def row(quiz="Quiz FEB", pergunta="Pergunta 1?", correta="B", **kw):
    base = {
        "quiz": quiz, "categoria": "História", "pergunta": pergunta,
        "alternativa_a": "Um", "alternativa_b": "Dois", "alternativa_c": "Três",
        "alternativa_d": "", "alternativa_e": "", "correta": correta,
        "explicacao": "Porque sim", "ordem": "1", "imagem_url": "",
    }
    base.update(kw)
    return [base[c] for c in COLUMNS]


class ImportTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin", password="x", is_staff=True)
        self.user = User.objects.create_user("comum", password="x")
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def test_only_admin(self):
        anon = APIClient()
        self.assertEqual(anon.post(URL, {"file": xlsx([row()])}).status_code, 401)
        common = APIClient()
        common.force_authenticate(self.user)
        self.assertEqual(common.post(URL, {"file": xlsx([row()])}).status_code, 403)
        self.assertEqual(common.get("/api/admin/modelo-planilha/").status_code, 403)

    def test_import_xlsx(self):
        r = self.client.post(URL, {"file": xlsx([row(), row(pergunta="Pergunta 2?", correta="a")])})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["questoes_criadas"], 2)
        self.assertEqual(r.data["quizzes_criados"], ["Quiz FEB"])
        self.assertEqual(r.data["categorias_criadas"], ["História"])

        quiz = Quiz.objects.get(title="Quiz FEB")
        self.assertEqual(quiz.category.name, "História")
        q1 = quiz.questions.get(text="Pergunta 1?")
        self.assertEqual(q1.choices.count(), 3)
        self.assertEqual(q1.correct_choice.text, "Dois")
        self.assertEqual(q1.explanation, "Porque sim")

    def test_reimport_does_not_duplicate(self):
        self.client.post(URL, {"file": xlsx([row()])})
        r = self.client.post(URL, {"file": xlsx([row(), row(pergunta="Nova?")])})
        self.assertEqual(r.data["questoes_criadas"], 1)
        self.assertEqual(r.data["questoes_puladas"], 1)
        self.assertEqual(Question.objects.count(), 2)

    def test_existing_quiz_and_category_are_reused(self):
        cat = Category.objects.create(name="história")
        Quiz.objects.create(title="quiz feb", category=cat)
        r = self.client.post(URL, {"file": xlsx([row()])})
        self.assertEqual(r.data["quizzes_criados"], [])
        self.assertEqual(r.data["categorias_criadas"], [])
        self.assertEqual(Quiz.objects.count(), 1)

    def test_dry_run_writes_nothing(self):
        r = self.client.post(URL, {"file": xlsx([row()]), "dry_run": "true"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["dry_run"])
        self.assertEqual(r.data["questoes_criadas"], 1)
        self.assertEqual(Quiz.objects.count(), 0)
        self.assertEqual(Question.objects.count(), 0)

    def test_any_error_rolls_back_everything(self):
        rows = [
            row(),                                   # ok
            row(pergunta="Sem certa?", correta="E"),  # E vazia
            row(pergunta="", correta="A"),            # sem pergunta
            row(pergunta="Uma só?", alternativa_b="", alternativa_c="", correta="A"),
            row(pergunta="Letra?", correta="X"),
        ]
        r = self.client.post(URL, {"file": xlsx(rows)})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.data["ok"])
        self.assertEqual([e["linha"] for e in r.data["erros"]], [3, 4, 5, 6])
        self.assertEqual(Quiz.objects.count(), 0)
        self.assertEqual(Choice.objects.count(), 0)

    def test_missing_required_columns(self):
        r = self.client.post(URL, {"file": xlsx([["a", "b"]], header=["quiz", "outra"])})
        self.assertEqual(r.status_code, 400)
        self.assertIn("pergunta", r.data["detail"])

    def test_csv_with_semicolon_accents_and_aliases(self):
        text = (
            "Quiz;Categoria;Questão;A;B;C;Resposta;Explicação\n"
            "Quiz CSV;Geral;Quem comandou a FEB?;Mascarenhas de Moraes;Outro;Mais um;a;Ok\n"
        )
        f = SimpleUploadedFile("q.csv", text.encode("utf-8-sig"))
        r = self.client.post(URL, {"file": f})
        self.assertEqual(r.status_code, 200, r.data)
        q = Question.objects.get(text="Quem comandou a FEB?")
        self.assertEqual(q.correct_choice.text, "Mascarenhas de Moraes")

    def test_csv_excel_windows_encoding(self):
        text = "quiz,pergunta,alternativa_a,alternativa_b,correta\nAção,Questão?,Sim,Não,B\n"
        r = self.client.post(URL, {"file": SimpleUploadedFile("q.csv", text.encode("cp1252"))})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(Quiz.objects.filter(title="Ação").exists())

    def test_unsupported_file(self):
        r = self.client.post(URL, {"file": SimpleUploadedFile("q.pdf", b"%PDF-1.4")})
        self.assertEqual(r.status_code, 400)

    def test_nothing_sent(self):
        self.assertEqual(self.client.post(URL, {}).status_code, 400)

    def test_google_sheets_link(self):
        content = xlsx([row()]).read()
        resp = mock.Mock(status_code=200, content=content)
        with mock.patch("importer.services.requests.get", return_value=resp) as get:
            r = self.client.post(
                URL,
                {"url": "https://docs.google.com/spreadsheets/d/AbC_123-x/edit#gid=0"},
                format="json",
            )
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(
            get.call_args.args[0],
            "https://docs.google.com/spreadsheets/d/AbC_123-x/export?format=xlsx",
        )

    def test_private_google_sheet(self):
        resp = mock.Mock(status_code=200, content=b"<html>login</html>")
        with mock.patch("importer.services.requests.get", return_value=resp):
            r = self.client.post(URL, {"url": "https://docs.google.com/spreadsheets/d/abc/edit"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Qualquer pessoa com o link", r.data["detail"])

    def test_invalid_link(self):
        r = self.client.post(URL, {"url": "https://exemplo.com/planilha"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_template_is_importable(self):
        r = self.client.get("/api/admin/modelo-planilha/")
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(r.content))
        self.assertEqual([c.value for c in wb["questoes"][1]], COLUMNS)

        imp = self.client.post(URL, {"file": SimpleUploadedFile("m.xlsx", build_template_xlsx())})
        self.assertEqual(imp.status_code, 200, imp.data)
        self.assertEqual(imp.data["questoes_criadas"], 2)


def png_bytes():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(buf, "PNG")
    return buf.getvalue()


def make_zip(files):
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return SimpleUploadedFile("quiz.zip", buf.getvalue())


class ZipImportTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_user("adm", password="x", is_staff=True))

    def sheet_bytes(self, rows):
        return xlsx(rows).read()

    def test_zip_with_images_in_folders_and_accents(self):
        upload = make_zip({
            "quizzes/planilha.xlsx": self.sheet_bytes([
                row(imagem_url="4 Getúlio.JPG"),
                row(pergunta="Sem imagem?"),
            ]),
            "quizzes/imagens/4 Getúlio.JPG": png_bytes(),
            "__MACOSX/._4 Getúlio.JPG": b"lixo",
        })
        r = self.client.post(URL, {"file": upload})
        self.assertEqual(r.status_code, 200, r.data)
        q = Question.objects.get(text="Pergunta 1?")
        self.assertTrue(q.image.name.endswith(".jpg"))
        self.assertFalse(Question.objects.get(text="Sem imagem?").image)

    def test_zip_missing_image_rolls_back(self):
        upload = make_zip({
            "p.xlsx": self.sheet_bytes([row(imagem_url="nao_existe.png")]),
            "outra.png": png_bytes(),
        })
        r = self.client.post(URL, {"file": upload})
        self.assertEqual(r.status_code, 400)
        self.assertIn("não está no .zip", r.data["erros"][0]["erro"])
        self.assertEqual(Question.objects.count(), 0)

    def test_dry_run_zip_does_not_save_images(self):
        upload = make_zip({"p.xlsx": self.sheet_bytes([row(imagem_url="a.png")]), "a.png": png_bytes()})
        with mock.patch("importer.services._save_image") as save:
            r = self.client.post(URL, {"file": upload, "dry_run": "true"})
        self.assertEqual(r.status_code, 200, r.data)
        save.assert_not_called()

    def test_zip_needs_exactly_one_sheet(self):
        r = self.client.post(URL, {"file": make_zip({"a.png": png_bytes()})})
        self.assertEqual(r.status_code, 400)
        self.assertIn("exatamente uma planilha", r.data["detail"])

    def test_file_name_without_zip_is_explained(self):
        r = self.client.post(URL, {"file": xlsx([row(imagem_url="foto.jpg")])})
        self.assertEqual(r.status_code, 400)
        self.assertIn(".zip", r.data["erros"][0]["erro"])

    def test_google_drive_image_link(self):
        img = mock.MagicMock()
        img.__enter__.return_value = img
        img.status_code = 200
        img.headers = {"Content-Type": "image/png"}
        img.iter_content.return_value = [png_bytes()]
        with mock.patch("importer.services.requests.get", return_value=img) as get:
            r = self.client.post(URL, {"file": xlsx([row(
                imagem_url="https://drive.google.com/file/d/1oU5CxIQ-x_9/view?usp=drive_link"
            )])})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(
            get.call_args.args[0],
            "https://drive.google.com/uc?export=download&id=1oU5CxIQ-x_9",
        )
        self.assertTrue(Question.objects.get().image)

    def test_private_drive_image_is_explained(self):
        page = mock.MagicMock()
        page.__enter__.return_value = page
        page.status_code = 200
        page.headers = {"Content-Type": "text/html"}
        with mock.patch("importer.services.requests.get", return_value=page):
            r = self.client.post(URL, {"file": xlsx([row(
                imagem_url="https://drive.google.com/file/d/abc/view"
            )])})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Qualquer pessoa com o link", r.data["erros"][0]["erro"])


class LongChoiceTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(User.objects.create_user("a", password="x", is_staff=True))

    def test_long_choices(self):
        ok = "x" * 1000
        r = self.client.post(URL, {"file": xlsx([row(alternativa_d=ok)])})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(Choice.objects.filter(text=ok).exists())
        r = self.client.post(URL, {"file": xlsx([row(pergunta="Outra?", alternativa_d="y" * 1001)])})
        self.assertEqual(r.status_code, 400)
        self.assertIn("1000 caracteres", r.data["erros"][0]["erro"])
