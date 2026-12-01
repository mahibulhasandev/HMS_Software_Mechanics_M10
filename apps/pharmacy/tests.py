from django.test import SimpleTestCase
from apps.pharmacy.models import MedicineCategory, Medicine


class PharmacyTest(SimpleTestCase):

    def test_pharmacy_app_models_import(self):
        self.assertIsNotNone(MedicineCategory)
        self.assertIsNotNone(Medicine)

    def test_medicine_category_model_name(self):
        self.assertEqual(
            MedicineCategory._meta.model_name,
            "medicinecategory",
        )

    def test_medicine_category_table_name(self):
        self.assertEqual(
            MedicineCategory._meta.db_table,
            "pharmacy_medicine_categories",
        )


from types import SimpleNamespace

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase, APIClient

from apps.hospitals.models import Hospital
from apps.pharmacy.models import MedicineCategory,Medicine


class MedicineCategoryAPITest(APITestCase):

    def setUp(self):
        self.client = APIClient()

        # Create test hospital
        self.hospital = Hospital.objects.create(
            name="Test Hospital",
            registration_number="TEST-HOSP-001",
            address="Dhaka, Bangladesh",
            phone="01700000000",
            email="testhospital@example.com",
        )

        # Use superuser authentication for API tests
        self.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=True,
        )

        self.client.force_authenticate(user=self.user)

        self.list_url = reverse("medicine-category-list")

        self.category = MedicineCategory.objects.create(
            hospital=self.hospital,
            name="General Medicine",
            description="General medicine category",
            is_active=True,
        )

        self.detail_url = reverse(
            "medicine-category-detail",
            kwargs={"pk": self.category.pk},
        )

    def test_create_category(self):
        data = {
            "hospital": str(self.hospital.pk),
            "name": "Antibiotics",
            "description": "Antibiotic medicines",
            "is_active": True,
        }

        response = self.client.post(
            self.list_url,
            data,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            MedicineCategory.objects.filter(name="Antibiotics").exists()
        )

    def test_list_categories(self):
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_retrieve_category(self):
        response = self.client.get(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "General Medicine")

    def test_update_category(self):
        data = {
            "name": "Updated Medicine",
        }

        response = self.client.patch(
            self.detail_url,
            data,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "Updated Medicine")

    def test_delete_category(self):
        response = self.client.delete(self.detail_url)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            MedicineCategory.objects.filter(
                pk=self.category.pk
            ).exists()
        )

class MedicineAPITest(APITestCase):

    def setUp(self):
        self.client = APIClient()

        self.hospital = Hospital.objects.create(
            name="Medicine Test Hospital",
            registration_number="MED-TEST-001",
            address="Dhaka, Bangladesh",
            phone="01800000000",
            email="medtest@example.com",
        )

        self.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=True,
        )

        self.client.force_authenticate(user=self.user)

        self.category = MedicineCategory.objects.create(
            hospital=self.hospital,
            name="Test Category",
            description="Medicine test category",
            is_active=True,
        )

        self.list_url = reverse("medicine-list")

        self.medicine = Medicine.objects.create(
            hospital=self.hospital,
            category=self.category,
            medicine_code="MED-TEST-001",
            name="Paracetamol",
            generic_name="Paracetamol",
            medicine_type="tablet",
            strength="500mg",
            unit="tablet",
            purchase_price="2.00",
            selling_price="3.00",
            reorder_level=100,
            description="Test medicine",
            is_active=True,
        )

        self.detail_url = reverse(
            "medicine-detail",
            kwargs={"pk": self.medicine.pk},
        )

    def test_create_medicine(self):
        data = {
            "hospital": str(self.hospital.pk),
            "category": str(self.category.pk),
            "manufacturer": None,
            "medicine_code": "MED-TEST-002",
            "name": "Napa",
            "generic_name": "Paracetamol",
            "medicine_type": "tablet",
            "strength": "500mg",
            "unit": "tablet",
            "purchase_price": "2.00",
            "selling_price": "3.00",
            "reorder_level": 100,
            "description": "Test medicine",
            "is_active": True,
        }

        response = self.client.post(
            self.list_url,
            data,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        self.assertTrue(
            Medicine.objects.filter(
                medicine_code="MED-TEST-002"
            ).exists()
        )

    def test_list_medicines(self):
        response = self.client.get(self.list_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(len(response.data), 1)

    def test_retrieve_medicine(self):
        response = self.client.get(self.detail_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["name"],
            "Paracetamol",
        )

    def test_update_medicine(self):
        data = {
            "name": "Updated Paracetamol",
        }

        response = self.client.patch(
            self.detail_url,
            data,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.medicine.refresh_from_db()

        self.assertEqual(
            self.medicine.name,
            "Updated Paracetamol",
        )

    def test_delete_medicine(self):
        response = self.client.delete(self.detail_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertFalse(
            Medicine.objects.filter(
                pk=self.medicine.pk
            ).exists()
        )
