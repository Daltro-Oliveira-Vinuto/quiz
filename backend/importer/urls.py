from django.urls import path

from . import views

urlpatterns = [
    path("importar/", views.import_spreadsheet, name="admin-import"),
    path("modelo-planilha/", views.template, name="admin-import-template"),
]
