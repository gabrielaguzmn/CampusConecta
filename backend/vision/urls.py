from django.urls import path

from vision.views import AnalizarImagenView, AnalizarOcrImagenView

urlpatterns = [
    # CREATE-1 · OCR y prellenado del formulario (incluido bajo /api/ia/).
    path("imagenes/analizar/", AnalizarOcrImagenView.as_view(), name="ia-analizar-imagen"),
    # CREATE-2 · sugerencia de categoría (incluido bajo /api/vision/).
    path("analizar-imagen/", AnalizarImagenView.as_view(), name="vision-analizar-imagen"),
]
