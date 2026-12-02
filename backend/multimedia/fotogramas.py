"""MEDIA-2: extracción de los fotogramas que se mandan a analizar, con OpenCV."""

import cv2

from multimedia.errores import ErrorAnalisis

CANTIDAD = 3
# Posiciones del video (fracción de su duración): se evitan el inicio y el final, que suelen ser títulos o negros.
POSICIONES = (0.2, 0.5, 0.8)
LADO_MAXIMO = 640
CALIDAD_JPEG = 80


def _contar_fotogramas(ruta):
    captura = cv2.VideoCapture(ruta)
    try:
        total = int(captura.get(cv2.CAP_PROP_FRAME_COUNT))
        if total > 0:
            return total
        # Algunos WebM no declaran cuántos fotogramas tienen: se cuentan recorriéndolos.
        total = 0
        while captura.grab():
            total += 1
        return total
    finally:
        captura.release()


def _reducir(fotograma):
    alto, ancho = fotograma.shape[:2]
    escala = LADO_MAXIMO / max(alto, ancho)
    if escala < 1:
        fotograma = cv2.resize(fotograma, (round(ancho * escala), round(alto * escala)), interpolation=cv2.INTER_AREA)
    return fotograma


def extraer_fotogramas(ruta):
    """Devuelve hasta 3 fotogramas (bytes JPEG) tomados al 20 %, 50 % y 80 % del video, reducidos a 640 px de lado
    mayor. Si el video tiene menos de 3 fotogramas devuelve los que tenga."""
    total = _contar_fotogramas(ruta)
    if total <= 0:
        raise ErrorAnalisis("El video no tiene fotogramas legibles.")
    objetivos = sorted({min(int(total * p), total - 1) for p in POSICIONES})
    captura = cv2.VideoCapture(ruta)
    imagenes = []
    try:
        indice = 0
        while indice <= objetivos[-1] and captura.grab():
            if indice in objetivos:
                leido, fotograma = captura.retrieve()
                if leido:
                    codificado, jpeg = cv2.imencode(
                        ".jpg", _reducir(fotograma), [cv2.IMWRITE_JPEG_QUALITY, CALIDAD_JPEG]
                    )
                    if codificado:
                        imagenes.append(jpeg.tobytes())
            indice += 1
    finally:
        captura.release()
    if not imagenes:
        raise ErrorAnalisis("No se pudo extraer ningún fotograma del video.")
    return imagenes
