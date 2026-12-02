from django.db import migrations


class Migration(migrations.Migration):
    """Une las dos raíces independientes incorporadas por los merges de visión."""

    dependencies = [
        ("vision", "0001_analisis_ia"),
        ("vision", "0001_initial"),
    ]

    operations = []
