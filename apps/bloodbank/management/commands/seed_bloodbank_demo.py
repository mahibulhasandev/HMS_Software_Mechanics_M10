from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.bloodbank.models import BloodGroup
from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus
from apps.hospitals.models import Hospital
from apps.patients.models import Patient

User = get_user_model()


class Command(BaseCommand):
    help = "Seed demo Hospitals, Blood Bank Employees, a Patient, and BloodGroups for Postman testing."

    @transaction.atomic
    def handle(self, *args, **options):
        hosp_a, _ = Hospital.objects.get_or_create(
            registration_number="REG-ALPHA-001",
            defaults={
                "name": "Hospital Alpha",
                "address": "Dhaka",
                "phone": "+8801700000001",
                "email": "alpha@hms.test",
            },
        )
        hosp_b, _ = Hospital.objects.get_or_create(
            registration_number="REG-BETA-001",
            defaults={
                "name": "Hospital Beta",
                "address": "Sylhet",
                "phone": "+8801700000002",
                "email": "beta@hms.test",
            },
        )

        user_a, created_a = User.objects.get_or_create(
            email="bb_alpha@hms.test",
            defaults={"first_name": "Alpha", "last_name": "BloodBank", "is_active": True},
        )
        if created_a or not user_a.has_usable_password():
            user_a.set_password("Password123!")
            user_a.save()

        Employee.objects.get_or_create(
            hospital=hosp_a,
            user=user_a,
            defaults={
                "employee_id": "BB-A-001",
                "designation": "Blood Bank Officer",
                "role": EmployeeRole.BLOOD_BANK_STAFF,
                "approval_status": ApprovalStatus.APPROVED,
                "employment_status": EmploymentStatus.ACTIVE,
            },
        )

        user_b, created_b = User.objects.get_or_create(
            email="bb_beta@hms.test",
            defaults={"first_name": "Beta", "last_name": "BloodBank", "is_active": True},
        )
        if created_b or not user_b.has_usable_password():
            user_b.set_password("Password123!")
            user_b.save()

        Employee.objects.get_or_create(
            hospital=hosp_b,
            user=user_b,
            defaults={
                "employee_id": "BB-B-001",
                "designation": "Blood Bank Officer",
                "role": EmployeeRole.BLOOD_BANK_STAFF,
                "approval_status": ApprovalStatus.APPROVED,
                "employment_status": EmploymentStatus.ACTIVE,
            },
        )

        patient_a, _ = Patient.objects.get_or_create(
            hospital=hosp_a,
            patient_number="PAT-BB-001",
            defaults={
                "first_name": "Rahim",
                "last_name": "Uddin",
                "gender": Patient.Gender.MALE,
                "phone": "+8801800000001",
            },
        )

        for abo in ("A", "B", "AB", "O"):
            for rh in ("+", "-"):
                BloodGroup.objects.get_or_create(
                    code=f"{abo}{rh}",
                    defaults={"abo": abo, "rh_factor": rh},
                )

        self.stdout.write(self.style.SUCCESS("Seeded Blood Bank demo data successfully!"))
        self.stdout.write(f"hospital_id (Alpha):          {hosp_a.id}")
        self.stdout.write(f"receiver_hospital_id (Beta):  {hosp_b.id}")
        self.stdout.write(f"patient_id (Alpha):           {patient_a.id}")
        self.stdout.write("Login A: email=bb_alpha@hms.test | password=Password123!")
        self.stdout.write("Login B: email=bb_beta@hms.test  | password=Password123!")
