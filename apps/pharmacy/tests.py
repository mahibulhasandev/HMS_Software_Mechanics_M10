from django.test import SimpleTestCase
from apps.pharmacy.models import MedicineCategory, Medicine
from apps.pharmacy.models import Supplier
from apps.pharmacy.models import Purchase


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

class SupplierAPITest(APITestCase):

    def setUp(self):
        self.client = APIClient()

        self.hospital = Hospital.objects.create(
            name="Supplier Test Hospital",
            registration_number="SUP-TEST-001",
            address="Dhaka, Bangladesh",
            phone="01900000000",
            email="suppliertest@example.com",
        )

        self.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=True,
        )

        self.client.force_authenticate(user=self.user)

        self.list_url = reverse("supplier-list")

        self.supplier = Supplier.objects.create(
            hospital=self.hospital,
            name="ABC Pharma",
            contact_person="Rahim",
            phone="01711111111",
            email="abc@example.com",
            address="Dhaka, Bangladesh",
            is_active=True,
        )

        self.detail_url = reverse(
            "supplier-detail",
            kwargs={"pk": self.supplier.pk},
        )

    def test_create_supplier(self):
        data = {
            "hospital": str(self.hospital.pk),
            "name": "XYZ Pharma",
            "contact_person": "Karim",
            "phone": "01822222222",
            "email": "xyz@example.com",
            "address": "Chittagong, Bangladesh",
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
            Supplier.objects.filter(name="XYZ Pharma").exists()
        )

    def test_list_suppliers(self):
        response = self.client.get(self.list_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertIn(
            b"ABC Pharma",
            response.content,
        )

    def test_retrieve_supplier(self):
        response = self.client.get(self.detail_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.assertEqual(
            response.data["name"],
            "ABC Pharma",
        )

    def test_update_supplier(self):
        data = {
            "name": "Updated ABC Pharma",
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

        self.supplier.refresh_from_db()

        self.assertEqual(
            self.supplier.name,
            "Updated ABC Pharma",
        )

    def test_delete_supplier(self):
        response = self.client.delete(self.detail_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertFalse(
            Supplier.objects.filter(
                pk=self.supplier.pk
            ).exists()
        )

    def test_create_supplier_without_name(self):
        data = {
            "hospital": str(self.hospital.pk),
            "contact_person": "Rahim",
            "phone": "01933333333",
            "email": "noname@example.com",
            "address": "Dhaka, Bangladesh",
            "is_active": True,
        }

        response = self.client.post(
            self.list_url,
            data,
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            Supplier.objects.filter(
                email="noname@example.com"
            ).exists()
        )

    def test_supplier_model_name(self):
        self.assertEqual(
            Supplier._meta.model_name,
            "supplier",
        )

class PurchaseAPITest(APITestCase):

    def setUp(self):
        from types import SimpleNamespace

        from apps.pharmacy.models import (
            Supplier,
            Purchase,
            PurchaseItem,
        )

        self.hospital = Hospital.objects.create(
            name="Purchase Test Hospital",
            registration_number="PUR-TEST-HOSP-001",
            address="Dhaka, Bangladesh",
            phone="01700000001",
            email="purchase-test@example.com",
        )

        self.user = SimpleNamespace(
            is_authenticated=True,
            is_superuser=True,
        )
        self.client.force_authenticate(user=self.user)

        self.category = MedicineCategory.objects.create(
            hospital=self.hospital,
            name="Purchase Test Category",
        )

        self.medicine = Medicine.objects.create(
            hospital=self.hospital,
            category=self.category,
            medicine_code="PUR-MED-001",
            name="Purchase Test Medicine",
            generic_name="Test Medicine",
            medicine_type="tablet",
            strength="500mg",
            unit="tablet",
            purchase_price="2.00",
            selling_price="3.00",
            reorder_level=10,
            is_active=True,
        )

        self.supplier = Supplier.objects.create(
            hospital=self.hospital,
            name="Purchase Test Supplier",
            phone="01700000002",
            is_active=True,
        )

        self.purchase_data = {
            "hospital": str(self.hospital.id),
            "supplier": str(self.supplier.id),
            "purchase_number": "PUR-TEST-001",
            "purchase_date": "2026-12-03",
            "discount": "0.00",
            "notes": "Purchase API test",
            "items": [
                {
                    "medicine": str(self.medicine.id),
                    "batch_number": "BATCH-TEST-001",
                    "manufacturing_date": "2026-01-01",
                    "expiry_date": "2028-12-31",
                    "quantity": 100,
                    "unit_price": "2.00",
                }
            ],
        }

    def test_create_purchase(self):
        response = self.client.post(
            reverse("purchase-list"),
            self.purchase_data,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        self.assertEqual(
            Purchase.objects.filter(
                purchase_number="PUR-TEST-001"
            ).count(),
            1,
        )

    def test_purchase_list(self):
        response = self.client.get(reverse("purchase-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_purchase_detail(self):
        from apps.pharmacy.models import Purchase

        purchase = Purchase.objects.create(
            hospital=self.hospital,
            supplier=self.supplier,
            purchase_number="PUR-DETAIL-001",
            purchase_date="2026-12-03",
        )

        response = self.client.get(
            reverse("purchase-detail", kwargs={"pk": purchase.pk})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_receive_purchase(self):
        from apps.pharmacy.models import (
            Purchase,
            PurchaseItem,
            MedicineBatch,
            StockTransaction,
        )

        purchase = Purchase.objects.create(
            hospital=self.hospital,
            supplier=self.supplier,
            purchase_number="PUR-RECEIVE-001",
            purchase_date="2026-12-03",
        )

        PurchaseItem.objects.create(
            hospital=self.hospital,
            purchase=purchase,
            medicine=self.medicine,
            batch_number="BATCH-RECEIVE-001",
            manufacturing_date="2026-01-01",
            expiry_date="2028-12-31",
            quantity=50,
            unit_price="2.00",
            total_price="100.00",
        )

        response = self.client.post(
            reverse("purchase-receive", kwargs={"pk": purchase.pk}),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        purchase.refresh_from_db()
        self.assertEqual(purchase.status, "received")

        self.assertTrue(
            MedicineBatch.objects.filter(
                medicine=self.medicine,
                batch_number="BATCH-RECEIVE-001",
            ).exists()
        )

        self.assertTrue(
            StockTransaction.objects.filter(
                reference_number="PUR-RECEIVE-001"
            ).exists()
        )
