import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("vision", "0001_analisis_ia"),
        ("eventos", "0007_evento_eliminado_fecha_eliminado"),
    ]

    operations = [
        migrations.CreateModel(
            name="AnalisisVisual",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sha256", models.CharField(max_length=64)),
                ("tipo_archivo", models.CharField(max_length=10)),
                ("estado", models.CharField(default="PENDING", max_length=20)),
                ("confianza", models.FloatField(blank=True, null=True)),
                ("respuesta_normalizada", models.JSONField(blank=True, default=dict)),
                ("proveedor", models.CharField(blank=True, max_length=30)),
                ("modelo", models.CharField(blank=True, max_length=100)),
                ("clasificador_version", models.CharField(blank=True, max_length=30)),
                ("mapeo_version", models.CharField(blank=True, max_length=30)),
                ("mensaje", models.TextField(blank=True)),
                ("creado_en", models.DateTimeField(default=django.utils.timezone.now)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("categoria", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="eventos.categoria")),
            ],
            options={
                "indexes": [models.Index(fields=["sha256", "tipo_archivo"], name="vision_anal_sha256_03bcfa_idx")],
            },
        ),
        migrations.AddConstraint(
            model_name="analisisvisual",
            constraint=models.UniqueConstraint(fields=("sha256", "tipo_archivo", "clasificador_version", "mapeo_version"), name="vision_unico_contenido_version"),
        ),
    ]
