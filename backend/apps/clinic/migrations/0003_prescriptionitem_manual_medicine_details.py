from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("clinic", "0002_consultation_completed_at_consultation_status_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="prescriptionitem",
            name="manual_medicine_name",
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name="prescriptionitem",
            name="manual_medicine_details",
            field=models.TextField(blank=True),
        ),
    ]
