# backend/importer/views.py
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from .services import (
    MAX_ZIP_BYTES,
    ImportErrorMsg,
    build_template_xlsx,
    fetch_google_sheet,
    import_rows,
    read_rows_from_bytes,
    read_zip,
)


def _truthy(value):
    return str(value).strip().lower() in ("1", "true", "sim", "yes", "on")


@api_view(["POST"])
@permission_classes([IsAdminUser])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def import_spreadsheet(request):
    """
    POST /api/admin/importar/
    Só para admin (is_staff) logado.

    Envie UM dos dois:
      - file:  arquivo .xlsx, .csv ou .zip (planilha + imagens) (multipart/form-data)
      - url:   link de uma planilha do Google Sheets
    Opcional:
      - dry_run=true  -> só valida, não grava nada
    """
    dry_run = _truthy(request.data.get("dry_run", "false"))
    upload = request.FILES.get("file")
    url = (request.data.get("url") or "").strip()

    images = None
    try:
        if upload and upload.name.lower().endswith(".zip"):
            header, rows, images = read_zip(upload.read(MAX_ZIP_BYTES + 1))
        elif upload:
            data = upload.read(5 * 1024 * 1024 + 1)
            header, rows = read_rows_from_bytes(data, upload.name)
        elif url:
            header, rows = read_rows_from_bytes(fetch_google_sheet(url), "planilha.xlsx")
        else:
            return Response(
                {"detail": "Envie um arquivo (.xlsx, .csv ou .zip) ou o link do Google Sheets."},
                status=status.HTTP_400_BAD_REQUEST,
            )
    except ImportErrorMsg as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    result = import_rows(header, rows, dry_run=dry_run, images=images).as_dict()
    code = status.HTTP_200_OK if result["ok"] else status.HTTP_400_BAD_REQUEST
    return Response(result, status=code)


@api_view(["GET"])
@permission_classes([IsAdminUser])
def template(request):
    """GET /api/admin/modelo-planilha/ — baixa o modelo .xlsx."""
    response = HttpResponse(
        build_template_xlsx(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="modelo_quiz.xlsx"'
    return response
