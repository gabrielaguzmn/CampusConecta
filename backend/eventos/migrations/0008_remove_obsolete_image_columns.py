from django.db import migrations


OBSOLETE_COLUMNS = ("verificacion_imagen", "imagen_huella")


def remove_obsolete_columns(apps, schema_editor):
    table_name = "eventos_evento"
    connection = schema_editor.connection
    if table_name not in connection.introspection.table_names():
        return

    existing_columns = {
        column.name
        for column in connection.introspection.get_table_description(
            connection.cursor(), table_name
        )
    }
    for column_name in OBSOLETE_COLUMNS:
        if column_name in existing_columns:
            schema_editor.execute(
                "ALTER TABLE {} DROP COLUMN {}".format(
                    schema_editor.quote_name(table_name),
                    schema_editor.quote_name(column_name),
                )
            )


class Migration(migrations.Migration):
    dependencies = [
        ("eventos", "0007_evento_eliminado_fecha_eliminado"),
    ]

    operations = [
        migrations.RunPython(remove_obsolete_columns),
    ]
