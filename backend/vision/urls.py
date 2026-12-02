from django.urls import path

from vision import views

urlpatterns = [
    path("imagenes/analizar/", views.AnalizarImagenView.as_view(), name="ia-analizar-imagen"),
]
