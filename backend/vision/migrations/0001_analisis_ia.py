from django.db import migrations, models


class CreateModelIfMissing(migrations.CreateModel):
    """Keep a legacy analysis table intact when it predates the migration ledger."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.name)
        if model._meta.db_table in schema_editor.connection.introspection.table_names():
            return
        super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        return


def add_missing_provider_column(apps, schema_editor):
    model = apps.get_model("vision", "AnalisisIA")
    table = model._meta.db_table
    columns = {
        description.name
        for description in schema_editor.connection.introspection.get_table_description(
            schema_editor.connection.cursor(), table
        )
    }
    proveedor = model._meta.get_field("proveedor")
    if proveedor.column not in columns:
        schema_editor.add_field(model, proveedor)


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    _create_model = CreateModelIfMissing(
            name="AnalisisIA",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("huella", models.CharField(max_length=64)),
                ("operacion", models.CharField(choices=[("moderacion", "Moderación de imagen"), ("etiquetas", "Etiquetas de imagen"), ("ocr", "OCR"), ("etiquetas_video", "Etiquetas de video")], max_length=20)),
                ("version_modelo", models.CharField(max_length=200)),
                ("proveedor", models.CharField(blank=True, default="", max_length=40)),
                ("estado", models.CharField(choices=[("pendiente", "Pendiente"), ("en_proceso", "En proceso"), ("completado", "Completado"), ("error", "Error")], default="pendiente", max_length=12)),
                ("resultado", models.JSONField(blank=True, null=True)),
                ("codigo_error", models.CharField(blank=True, max_length=40)),
                ("intentos", models.PositiveSmallIntegerField(default=0)),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("completado_en", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "ordering": ["-creado_en", "-pk"],
                "constraints": [models.UniqueConstraint(fields=("huella", "operacion", "version_modelo"), name="analisis_unico_por_version")],
            },
        )

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                _create_model,
                migrations.RunPython(add_missing_provider_column, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.CreateModel(
                    name=_create_model.name,
                    fields=_create_model.fields,
                    options=_create_model.options,
                ),
            ],
        ),
    ]