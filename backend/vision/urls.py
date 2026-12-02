from django.urls import path

from vision.views import AnalizarImagenView

urlpatterns = [
    path("analizar-imagen/", AnalizarImagenView.as_view(), name="vision-analizar-imagen"),
    path("imagenes/analizar/", AnalizarImagenView.as_view(), name="vision-imagenes-analizar"),
]
