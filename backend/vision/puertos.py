from abc import ABC, abstractmethod


class ProveedorVision(ABC):
    nombre = ""

    @abstractmethod
    def clasificar(self, imagenes, categorias):
        """Devuelve el objeto JSON no confiable que entrega el proveedor."""
