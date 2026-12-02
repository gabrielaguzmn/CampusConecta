"""Guardia de uso (C10): límites por usuario para el análisis de imágenes, configurables por entorno."""

from django.conf import settings
from rest_framework.throttling import UserRateThrottle


class AnalisisPorMinutoThrottle(UserRateThrottle):
    scope = "vision_minuto"

    def get_rate(self):
        return f"{settings.VISION_THROTTLE_MINUTE}/min"


class AnalisisPorDiaThrottle(UserRateThrottle):
    scope = "vision_dia"

    def get_rate(self):
        return f"{settings.VISION_THROTTLE_DAY}/day"
