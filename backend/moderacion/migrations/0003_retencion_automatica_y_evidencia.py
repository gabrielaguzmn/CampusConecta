import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("moderacion", "0002_alter_registromoderacion_tipo_accion"),
        ("vision", "0001_analisis_ia"),
    ]

    operations = [
        migrations.AddField(
            model_name="casoreporte",
            name="retencion_automatica",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name="registromoderacion",
            name="administrador",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="cuentas.usuario"),
        ),
        migrations.AlterField(
            model_name="registromoderacion",
            name="tipo_accion",
            field=models.CharField(choices=[("ocultar", "Ocultar"), ("restaurar", "Restaurar"), ("suspender", "Suspender"), ("reactivar", "Reactivar"), ("eliminar", "Eliminar"), ("retener", "Retener automáticamente"), ("aprobar", "Aprobar")], max_length=20),
        ),
        migrations.AddField(
            model_name="registromoderacion",
            name="analisis",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="vision.analisisia"),
        ),
        migrations.AddConstraint(
            model_name="registromoderacion",
            constraint=models.CheckConstraint(
                condition=Q(administrador__isnull=False) | Q(tipo_accion="retener"),
                name="moderacion_actor_sistema_solo_retener",
            ),
        ),
    ]