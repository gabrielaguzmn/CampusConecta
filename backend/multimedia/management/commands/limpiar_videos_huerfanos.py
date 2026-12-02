from django.core.management.base import BaseCommand
from django.db import transaction

from multimedia.servicios import limpiar_videos_huerfanos


class Command(BaseCommand):
    help = (
        "Borra los videos que se subieron al crear un evento que nunca se publicó (sin evento asociado), "
        "con más de --horas de antigüedad. Se puede programar, por ejemplo, una vez al día."
    )

    def add_arguments(self, parser):
        parser.add_argument("--horas", type=int, default=24, help="Antigüedad mínima en horas (por defecto 24).")

    def handle(self, *args, horas, **opciones):
        with transaction.atomic():
            cantidad = limpiar_videos_huerfanos(horas)
        self.stdout.write(self.style.SUCCESS(f"Videos huérfanos borrados: {cantidad}."))
