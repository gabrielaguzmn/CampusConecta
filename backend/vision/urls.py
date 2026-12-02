from django.urls import path

from vision.views import AnalizarImagenView

urlpatterns = [
    path("analizar-imagen/", AnalizarImagenView.as_view(), name="vision-analizar-imagen"),
]
