export function getDoctorProfileRowState(employee, doctorProfile) {
  if (doctorProfile) {
    return {
      kind: 'profile',
      name: `Dr. ${doctorProfile.first_name} ${doctorProfile.last_name}`.trim(),
      doctorCode: doctorProfile.doctor_code,
      departmentId: doctorProfile.department,
      status: doctorProfile.status,
    };
  }
  if (employee.role !== 'doctor') return { kind: 'not_doctor' };
  if (employee.approval_status === 'approved' && employee.employment_status === 'active') {
    return { kind: 'create' };
  }
  return { kind: 'ineligible' };
}

export function toActiveDoctorOptions(doctors) {
  return doctors
    .filter((doctor) => doctor.status === 'active')
    .map((doctor) => ({
      id: doctor.id,
      label: `Dr. ${doctor.first_name} ${doctor.last_name} (${doctor.doctor_code})`,
    }));
}

export function doctorDropdownPlaceholder({ loading, error, doctors }) {
  if (error) return 'Unable to load active doctors';
  if (loading) return 'Loading active doctors...';
  return doctors.length ? 'Select Doctor...' : 'No active doctors available';
}

export async function createDoctorProfileAndRefresh(payload, createProfile, refresh) {
  const profile = await createProfile(payload);
  await refresh();
  return profile;
}
