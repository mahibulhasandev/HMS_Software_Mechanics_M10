from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("diagnostic", "0002_diagnostic_workflow_integration"),
    ]

    operations = [
        migrations.AlterField(
            model_name="testorderitem",
            name="diagnostic_test",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="order_items",
                to="diagnostic.diagnostictest",
            ),
        ),
        migrations.AddField(
            model_name="testorderitem",
            name="manual_test_name",
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name="testorderitem",
            name="manual_test_details",
            field=models.TextField(blank=True),
        ),
        migrations.AlterField(
            model_name="testorderitem",
            name="price_at_order",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
    ]
