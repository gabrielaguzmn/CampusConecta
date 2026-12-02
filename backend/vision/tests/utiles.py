import io

from PIL import Image


def imagen_bytes(formato="PNG", tamano=(20, 20), color="red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", tamano, color).save(buffer, formato)
    return buffer.getvalue()


CATALOGO = [
    {"id": 1, "nombre": "Plazoleta Central", "codigo": "E:PlazoletaCentral"},
    {"id": 2, "nombre": "Edificio E1", "codigo": "E:E1"},
    {"id": 3, "nombre": "Edificios E27 y E28", "codigo": "E:E27-E28"},
    {"id": 4, "nombre": "Lago Central", "codigo": "D:LagoCentral"},
    {"id": 5, "nombre": "Hall de los Pasos Perdidos", "codigo": "E:HallDeLosPasosPerdidos"},
    {"id": 6, "nombre": "Edificio D12", "codigo": "D:D12"},
]
