from django.db import migrations, models
from django.db.models import Count


def ensure_no_duplicate_invoice_numbers(apps, schema_editor):
    Invoice = apps.get_model("accounting", "Invoice")
    database = schema_editor.connection.alias

    duplicates = list(
        Invoice.objects.using(database)
        .values("hospital_id", "invoice_number")
        .annotate(record_count=Count("id"))
        .filter(record_count__gt=1)
        .values_list("hospital_id", "invoice_number", "record_count")[:10]
    )

    if duplicates:
        raise RuntimeError(
            "Cannot add uq_invoice_hospital_number: duplicate "
            "(hospital_id, invoice_number) pairs exist. "
            f"Examples: {duplicates}"
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounting", "0018_revoke_unneeded_update_privileges"),
    ]

    operations = [
        migrations.RunPython(
            ensure_no_duplicate_invoice_numbers,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name="invoice",
            constraint=models.UniqueConstraint(
                fields=("hospital_id", "invoice_number"),
                name="uq_invoice_hospital_number",
            ),
        ),
    ]
