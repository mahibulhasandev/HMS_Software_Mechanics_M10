# Generated for Diagnostic integration with Patient, Clinic and Accounting.
import django.db.models.deletion
import uuid
from django.utils import timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("diagnostic", "0001_initial"),
        ("patients", "0001_initial"),
        ("clinic", "0001_initial"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="testorder",
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddField(
            model_name="testorder",
            name="patient",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="diagnostic_orders",
                to="patients.patient",
            ),
        ),
        migrations.AddField(
            model_name="testorder",
            name="patient_visit",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="diagnostic_orders",
                to="patients.patientvisit",
            ),
        ),
        migrations.AddField(
            model_name="testorder",
            name="source_type",
            field=models.CharField(
                blank=True,
                choices=[
                    ("internal_prescription", "Internal Prescription"),
                    ("external_prescription", "External Prescription"),
                    ("self_request", "Self Request"),
                ],
                db_index=True,
                max_length=32,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="testorder",
            name="internal_prescription",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="diagnostic_orders",
                to="clinic.prescription",
            ),
        ),
        migrations.AddField(
            model_name="testorder",
            name="external_doctor_name",
            field=models.CharField(blank=True, max_length=180),
        ),
        migrations.AddField(
            model_name="testorder",
            name="external_hospital_name",
            field=models.CharField(blank=True, max_length=180),
        ),
        migrations.AddField(
            model_name="testorder",
            name="external_prescription_reference",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name="testorder",
            name="external_prescription_file_url",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="testorder",
            name="created_by_hospital_user_id",
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.AlterField(
            model_name="testorder",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "Pending"),
                    ("sample_collected", "Sample Collected"),
                    ("processing", "Processing"),
                    ("completed", "Completed"),
                    ("cancelled", "Cancelled"),
                ],
                db_index=True,
                default="pending",
                max_length=24,
            ),
        ),
        migrations.AlterField(
            model_name="testorderitem",
            name="status",
            field=models.CharField(
                choices=[
                    ("ordered", "Ordered"),
                    ("sample_collected", "Sample Collected"),
                    ("processing", "Processing"),
                    ("completed", "Completed"),
                    ("cancelled", "Cancelled"),
                ],
                db_index=True,
                default="ordered",
                max_length=24,
            ),
        ),
        migrations.AlterField(
            model_name="testresult",
            name="entered_by_hospital_user_id",
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.AlterField(
            model_name="diagnostictest",
            name="category",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="diagnostic_tests",
                to="diagnostic.testcategory",
            ),
        ),
        migrations.AlterField(
            model_name="diagnosticreport",
            name="status",
            field=models.CharField(
                choices=[
                    ("draft", "Draft"),
                    ("ready_for_verification", "Ready for Verification"),
                    ("verified", "Verified"),
                    ("rejected", "Rejected"),
                ],
                db_index=True,
                default="draft",
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="diagnosticreport",
            name="released_at",
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
        migrations.CreateModel(
            name="ReportAccessToken",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("hospital_id", models.UUIDField(db_index=True)),
                ("token_hash", models.CharField(max_length=64, unique=True)),
                ("expires_at", models.DateTimeField(db_index=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("created_by_hospital_user_id", models.UUIDField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("report", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="access_tokens",
                    to="diagnostic.diagnosticreport",
                )),
            ],
            options={
                "db_table": "diagnostic_report_access_tokens",
            },
        ),
        migrations.AddIndex(
            model_name="reportaccesstoken",
            index=models.Index(fields=["hospital_id", "report"], name="diag_token_hosp_report_idx"),
        ),
        migrations.CreateModel(
            name="ReportDelivery",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("hospital_id", models.UUIDField(db_index=True)),
                ("method", models.CharField(
                    choices=[("digital", "Digital"), ("printed", "Printed")],
                    max_length=12,
                )),
                ("delivered_to", models.CharField(blank=True, max_length=180)),
                ("delivered_by_hospital_user_id", models.UUIDField(blank=True, null=True)),
                ("delivered_at", models.DateTimeField(default=timezone.now)),
                ("notes", models.TextField(blank=True)),
                ("report", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="deliveries",
                    to="diagnostic.diagnosticreport",
                )),
            ],
            options={
                "db_table": "diagnostic_report_deliveries",
            },
        ),
        migrations.AddIndex(
            model_name="reportdelivery",
            index=models.Index(fields=["hospital_id", "report"], name="diag_delivery_hosp_report_idx"),
        ),
        migrations.AddIndex(
            model_name="reportdelivery",
            index=models.Index(fields=["hospital_id", "method"], name="diag_delivery_hosp_method_idx"),
        ),
        migrations.AddIndex(
            model_name="testorder",
            index=models.Index(fields=["hospital_id", "status"], name="diag_order_hosp_status_idx"),
        ),
        migrations.AddIndex(
            model_name="testorder",
            index=models.Index(fields=["hospital_id", "patient"], name="diag_order_hosp_patient_idx"),
        ),
        migrations.AddIndex(
            model_name="testorder",
            index=models.Index(fields=["hospital_id", "created_at"], name="diag_order_hosp_created_idx"),
        ),
        migrations.AddIndex(
            model_name="testorderitem",
            index=models.Index(fields=["hospital_id", "status"], name="diag_item_hosp_status_idx"),
        ),
        migrations.AddIndex(
            model_name="testresult",
            index=models.Index(fields=["hospital_id", "test_order_item"], name="diag_result_hosp_item_idx"),
        ),
        migrations.AddIndex(
            model_name="diagnosticreport",
            index=models.Index(fields=["hospital_id", "status"], name="diag_report_hosp_status_idx"),
        ),
    ]
