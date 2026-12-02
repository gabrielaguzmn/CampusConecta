import django.db.models.deletion
from django.db import migrations, models


def vincular_analisis_existente(apps, schema_editor):
    Evento = apps.get_model("eventos", "Evento")
    AnalisisIA = apps.get_model("vision", "AnalisisIA")
    base = schema_editor.connection.alias
    eventos = Evento._base_manager.using(base).exclude(imagen_huella="").iterator()
    for evento in eventos:
        analisis = (
            AnalisisIA.objects.using(base)
            .filter(huella=evento.imagen_huella, operacion="moderacion")
            .order_by("-creado_en", "-pk")
            .first()
        )
        if analisis:
            Evento._base_manager.using(base).filter(pk=evento.pk).update(analisis_imagen_id=analisis.pk)


class Migration(migrations.Migration):
    dependencies = [
        ("eventos", "0008_verificacion_imagen"),
        ("vision", "0001_analisis_ia"),
    ]

    operations = [
        migrations.AddField(
            model_name="evento",
            name="analisis_imagen",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="eventos",
                to="vision.analisisia",
            ),
        ),
        migrations.RunPython(vincular_analisis_existente, migrations.RunPython.noop),
    ]