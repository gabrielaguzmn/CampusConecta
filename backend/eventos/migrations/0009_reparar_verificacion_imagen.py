from django.db import migrations


def agregar_columnas_si_faltan(apps, schema_editor):
    """Repara instalaciones donde 0008 quedó registrada sin ejecutar sus ALTER TABLE."""
    modelo = apps.get_model("eventos", "Evento")
    tabla = modelo._meta.db_table
    columnas = {
        descripcion.name
        for descripcion in schema_editor.connection.introspection.get_table_description(
            schema_editor.connection.cursor(), tabla
        )
    }
    for nombre in ("verificacion_imagen", "imagen_huella"):
        campo = modelo._meta.get_field(nombre)
        if campo.column not in columnas:
            schema_editor.add_field(modelo, campo)


class Migration(migrations.Migration):
    dependencies = [("eventos", "0008_verificacion_imagen")]

    operations = [
        migrations.RunPython(agregar_columnas_si_faltan, migrations.RunPython.noop),
    ]
