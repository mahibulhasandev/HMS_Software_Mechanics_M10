import datetime
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.models import ApprovalStatus, Employee, EmployeeRole, EmploymentStatus
from apps.hospitals.models import Hospital
from apps.patients.models import Patient

from apps.bloodbank.models import (
    BloodDonation,
    BloodDonor,
    BloodGroup,
    BloodIssue,
    BloodRequest,
    BloodRequestItem,
    BloodRequestResponse,
    BloodRequestResponseItem,
    BloodScreeningTest,
    BloodTransfer,
    BloodTransferItem,
    BloodUnit,
    CrossmatchTest,
    HospitalConnection,
)

User = get_user_model()


class BloodBankAPITests(APITestCase):
    def setUp(self):
        self.hosp_a = Hospital.objects.create(
            name="Hospital Alpha",
            registration_number="REG-ALPHA-1",
            address="Dhaka",
            phone="+8801700000001",
            email="alpha@hospital.test",
        )
        self.hosp_b = Hospital.objects.create(
            name="Hospital Beta",
            registration_number="REG-BETA-1",
            address="Sylhet",
            phone="+8801700000002",
            email="beta@hospital.test",
        )

        self.bg_o_pos = BloodGroup.objects.create(code="O+", abo="O", rh_factor="+")
        self.bg_a_pos = BloodGroup.objects.create(code="A+", abo="A", rh_factor="+")

        # Users & Employees
        self.admin_a_user = User.objects.create_user(email="admin_a@test.com", password="pw")
        self.admin_a = Employee.objects.create(
            user=self.admin_a_user,
            hospital=self.hosp_a,
            employee_id="EMP-A-01",
            designation="Admin",
            role=EmployeeRole.HOSPITAL_ADMIN,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        self.bb_a_user = User.objects.create_user(email="bb_a@test.com", password="pw")
        self.bb_a = Employee.objects.create(
            user=self.bb_a_user,
            hospital=self.hosp_a,
            employee_id="EMP-A-02",
            designation="Blood Bank Officer",
            role=EmployeeRole.BLOOD_BANK_STAFF,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        self.doc_a_user = User.objects.create_user(email="doc_a@test.com", password="pw")
        self.doc_a = Employee.objects.create(
            user=self.doc_a_user,
            hospital=self.hosp_a,
            employee_id="EMP-A-03",
            designation="Doctor",
            role=EmployeeRole.DOCTOR,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        self.bb_b_user = User.objects.create_user(email="bb_b@test.com", password="pw")
        self.bb_b = Employee.objects.create(
            user=self.bb_b_user,
            hospital=self.hosp_b,
            employee_id="EMP-B-01",
            designation="Blood Bank Officer",
            role=EmployeeRole.BLOOD_BANK_STAFF,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        )

        self.patient_a = Patient.objects.create(
            hospital=self.hosp_a,
            patient_number="PAT-A-001",
            first_name="Rahim",
            last_name="Uddin",
            gender=Patient.Gender.MALE,
            phone="+8801800000001",
        )

    def test_unauthenticated_access_denied(self):
        res = self.client.get("/api/bloodbank/donors/")
        self.assertIn(res.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_hospital_isolation_and_rbac(self):
        donor_a = BloodDonor.objects.create(
            hospital=self.hosp_a,
            blood_group=self.bg_o_pos,
            donor_number="DON-A-1",
            full_name="Donor Alpha",
            dob=datetime.date(1995, 1, 1),
            gender=BloodDonor.Gender.MALE,
            phone="+8801711111111",
        )
        BloodDonor.objects.create(
            hospital=self.hosp_b,
            blood_group=self.bg_a_pos,
            donor_number="DON-B-1",
            full_name="Donor Beta",
            dob=datetime.date(1996, 1, 1),
            gender=BloodDonor.Gender.FEMALE,
            phone="+8801722222222",
        )

        # Blood bank staff A sees only Hospital A's donor
        self.client.force_authenticate(user=self.bb_a_user)
        res = self.client.get("/api/bloodbank/donors/", HTTP_X_HOSPITAL_ID=str(self.hosp_a.id))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)
        self.assertEqual(res.data[0]["donor_number"], "DON-A-1")

        # Blood bank staff A cannot access Hospital B
        res_b = self.client.get("/api/bloodbank/donors/", HTTP_X_HOSPITAL_ID=str(self.hosp_b.id))
        self.assertEqual(res_b.status_code, status.HTTP_403_FORBIDDEN)

        # Blood bank staff cannot delete donor (Admin only)
        res_del = self.client.delete(
            f"/api/bloodbank/donors/{donor_a.id}/",
            HTTP_X_HOSPITAL_ID=str(self.hosp_a.id),
        )
        self.assertEqual(res_del.status_code, status.HTTP_403_FORBIDDEN)

        # Doctor can create a BloodRequest, but cannot create a BloodDonor
        self.client.force_authenticate(user=self.doc_a_user)
        res_doc_donor = self.client.post(
            "/api/bloodbank/donors/",
            {
                "hospital": str(self.hosp_a.id),
                "blood_group": str(self.bg_o_pos.id),
                "donor_number": "DON-A-2",
                "full_name": "Blocked Donor",
                "dob": "1994-05-05",
                "gender": "male",
                "phone": "+8801733333333",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_a.id),
        )
        self.assertEqual(res_doc_donor.status_code, status.HTTP_403_FORBIDDEN)

        res_doc_req = self.client.post(
            "/api/bloodbank/requests/",
            {
                "hospital": str(self.hosp_a.id),
                "patient": str(self.patient_a.id),
                "urgency": "urgent",
                "needed_by": (timezone.now() + timedelta(hours=6)).isoformat(),
                "scope": "internal",
                "clinical_reason": "Surgery",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_a.id),
        )
        self.assertEqual(res_doc_req.status_code, status.HTTP_201_CREATED)

    def test_donation_screening_crossmatch_and_issue_workflow(self):
        self.client.force_authenticate(user=self.bb_a_user)
        donor = BloodDonor.objects.create(
            hospital=self.hosp_a,
            blood_group=self.bg_o_pos,
            donor_number="DON-A-10",
            full_name="Karim",
            dob=datetime.date(1992, 3, 15),
            gender=BloodDonor.Gender.MALE,
            phone="+8801744444444",
        )

        # 1. Record donation via API
        res_don = self.client.post(
            "/api/bloodbank/donations/",
            {"hospital": str(self.hosp_a.id), "donor": str(donor.id), "volume_ml": 450},
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_a.id),
        )
        self.assertEqual(res_don.status_code, status.HTTP_201_CREATED)
        donor.refresh_from_db()
        self.assertIsNotNone(donor.last_donation_date)

        # 2. Create BloodUnit (starts in QUARANTINE)
        now = timezone.now()
        unit = BloodUnit.objects.create(
            hospital=self.hosp_a,
            blood_group=self.bg_o_pos,
            donation_id=res_don.data["id"],
            unit_number="UNIT-A-100",
            component_type=BloodUnit.ComponentType.RBC,
            collected_at=now,
            expiry_date=(now + timedelta(days=35)).date(),
        )
        self.assertEqual(unit.status, BloodUnit.Status.QUARANTINE)

        # 3. Screening test negative -> unit becomes AVAILABLE
        res_scr = self.client.post(
            "/api/bloodbank/screening-tests/",
            {
                "hospital": str(self.hosp_a.id),
                "blood_unit": str(unit.id),
                "test_type": "hiv",
                "result": "negative",
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_a.id),
        )
        self.assertEqual(res_scr.status_code, status.HTTP_201_CREATED)
        unit.refresh_from_db()
        self.assertEqual(unit.status, BloodUnit.Status.AVAILABLE)

        # 4. BloodRequest & BloodRequestItem
        req = BloodRequest.objects.create(
            hospital=self.hosp_a,
            patient=self.patient_a,
            urgency=BloodRequest.Urgency.URGENT,
            needed_by=now + timedelta(hours=4),
        )
        req_item = BloodRequestItem.objects.create(
            hospital=self.hosp_a,
            blood_request=req,
            blood_group=self.bg_o_pos,
            component_type=BloodUnit.ComponentType.RBC,
            quantity_units=1,
        )

        # 5. Incompatible crossmatch cannot be issued
        bad_cm = CrossmatchTest.objects.create(
            hospital=self.hosp_a,
            blood_unit=unit,
            patient=self.patient_a,
            blood_request_item=req_item,
            result=CrossmatchTest.Result.INCOMPATIBLE,
            valid_until=now + timedelta(hours=24),
        )
        res_bad_issue = self.client.post(
            "/api/bloodbank/issues/",
            {
                "hospital": str(self.hosp_a.id),
                "blood_unit": str(unit.id),
                "patient": str(self.patient_a.id),
                "crossmatch_test": str(bad_cm.id),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_a.id),
        )
        self.assertEqual(res_bad_issue.status_code, status.HTTP_400_BAD_REQUEST)

        # 6. Compatible crossmatch -> issue succeeds, unit ISSUED, request FULFILLED
        good_cm = CrossmatchTest.objects.create(
            hospital=self.hosp_a,
            blood_unit=unit,
            patient=self.patient_a,
            blood_request_item=req_item,
            result=CrossmatchTest.Result.COMPATIBLE,
            valid_until=now + timedelta(hours=24),
        )
        res_issue = self.client.post(
            "/api/bloodbank/issues/",
            {
                "hospital": str(self.hosp_a.id),
                "blood_unit": str(unit.id),
                "patient": str(self.patient_a.id),
                "crossmatch_test": str(good_cm.id),
            },
            format="json",
            HTTP_X_HOSPITAL_ID=str(self.hosp_a.id),
        )
        self.assertEqual(res_issue.status_code, status.HTTP_201_CREATED)
        unit.refresh_from_db()
        req.refresh_from_db()
        req_item.refresh_from_db()
        self.assertEqual(unit.status, BloodUnit.Status.ISSUED)
        self.assertEqual(req_item.quantity_allocated, 1)
        self.assertEqual(req.status, BloodRequest.Status.FULFILLED)

    def test_inter_hospital_transfer_workflow(self):
        now = timezone.now()
        # Hospital A connects to Hospital B
        conn = HospitalConnection.objects.create(
            requester_hospital=self.hosp_a,
            receiver_hospital=self.hosp_b,
        )
        self.client.force_authenticate(user=self.bb_b_user)
        res_conn = self.client.post(
            f"/api/bloodbank/connections/{conn.id}/respond/",
            {"status": "accepted"},
            format="json",
        )
        self.assertEqual(res_conn.status_code, status.HTTP_200_OK)
        conn.refresh_from_db()
        self.assertEqual(conn.status, HospitalConnection.Status.ACCEPTED)

        # Hospital A requests blood on network; Hospital B has an available unit
        req = BloodRequest.objects.create(
            hospital=self.hosp_a,
            patient=self.patient_a,
            urgency=BloodRequest.Urgency.EMERGENCY,
            needed_by=now + timedelta(hours=2),
            scope=BloodRequest.Scope.NETWORK,
        )
        req_item = BloodRequestItem.objects.create(
            hospital=self.hosp_a,
            blood_request=req,
            blood_group=self.bg_o_pos,
            component_type=BloodUnit.ComponentType.RBC,
            quantity_units=1,
        )
        unit_b = BloodUnit.objects.create(
            hospital=self.hosp_b,
            blood_group=self.bg_o_pos,
            unit_number="UNIT-B-200",
            component_type=BloodUnit.ComponentType.RBC,
            collected_at=now - timedelta(days=1),
            expiry_date=(now + timedelta(days=30)).date(),
            status=BloodUnit.Status.AVAILABLE,
        )

        resp = BloodRequestResponse.objects.create(
            requesting_hospital=self.hosp_a,
            blood_request=req,
            responding_hospital=self.hosp_b,
            connection=conn,
            status=BloodRequestResponse.Status.ACCEPTED,
            responded_by=self.bb_b,
        )
        resp_item = BloodRequestResponseItem.objects.create(
            requesting_hospital=self.hosp_a,
            response=resp,
            blood_request=req,
            blood_request_item=req_item,
            blood_group=self.bg_o_pos,
            component_type=BloodUnit.ComponentType.RBC,
            quantity_accepted=1,
        )
        transfer = BloodTransfer.objects.create(
            request_response=resp,
            sending_hospital=self.hosp_b,
            receiving_hospital=self.hosp_a,
        )
        BloodTransferItem.objects.create(
            blood_transfer=transfer,
            request_response=resp,
            sending_hospital=self.hosp_b,
            receiving_hospital=self.hosp_a,
            response_item=resp_item,
            source_blood_unit=unit_b,
            blood_group=self.bg_o_pos,
            component_type=BloodUnit.ComponentType.RBC,
            expiry_date=unit_b.expiry_date,
            source_unit_number=unit_b.unit_number,
            source_collected_at=unit_b.collected_at,
        )

        # Hospital B dispatches
        res_disp = self.client.post(f"/api/bloodbank/transfers/{transfer.id}/dispatch/")
        self.assertEqual(res_disp.status_code, status.HTTP_200_OK)
        unit_b.refresh_from_db()
        self.assertEqual(unit_b.status, BloodUnit.Status.TRANSFERRED)

        # Hospital A receives -> creates new BloodUnit in Hospital A
        self.client.force_authenticate(user=self.bb_a_user)
        res_recv = self.client.post(f"/api/bloodbank/transfers/{transfer.id}/receive/")
        self.assertEqual(res_recv.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_recv.data["received_unit_ids"]), 1)
        received_unit = BloodUnit.objects.get(id=res_recv.data["received_unit_ids"][0])
        self.assertEqual(received_unit.hospital_id, self.hosp_a.id)
        self.assertEqual(received_unit.source_type, BloodUnit.SourceType.TRANSFER)
        self.assertEqual(received_unit.status, BloodUnit.Status.AVAILABLE)
