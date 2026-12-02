from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("eventos", "0007_evento_eliminado_fecha_eliminado")]

    operations = [
        migrations.AddField(
            model_name="evento",
            name="verificacion_imagen",
            field=models.CharField(
                choices=[("aprobada", "Aprobada"), ("pendiente", "Pendiente"), ("retenida", "Retenida")],
                default="aprobada",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="evento",
            name="imagen_huella",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]