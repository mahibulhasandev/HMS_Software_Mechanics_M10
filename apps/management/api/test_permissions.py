  def test_hospital_admin_can_access_management_api(self):
        self.client.force_authenticate(user=self.admin_user)

        response = self.client.get(
            self.url,
            HTTP_X_HOSPITAL_ID=str(self.hospital.id),
        )

        self.assertEqual(response.status_code, 200)

    def test_doctor_cannot_access_management_api(self):
        self.client.force_authenticate(user=self.doctor_user)

        response = self.client.get(
            self.url,
            HTTP_X_HOSPITAL_ID=str(self.hospital.id),
        )

        self.assertEqual(response.status_code, 403)
'@ | Set-Content .\apps\management\tests\test_permissions.py -Encoding UTF8