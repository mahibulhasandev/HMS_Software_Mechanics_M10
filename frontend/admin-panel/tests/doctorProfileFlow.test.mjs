import assert from 'node:assert/strict';
import test from 'node:test';

import {
  createDoctorProfileAndRefresh,
  doctorDropdownPlaceholder,
  getDoctorProfileRowState,
  toActiveDoctorOptions,
} from '../src/services/doctorProfileFlow.js';

const eligibleEmployee = {
  role: 'doctor',
  approval_status: 'approved',
  employment_status: 'active',
};

test('eligible Doctor employee gets the Create Doctor Profile action state', () => {
  assert.deepEqual(getDoctorProfileRowState(eligibleEmployee), { kind: 'create' });
});

test('existing profile displays its profile identity and status', () => {
  const profile = {
    first_name: 'Amina',
    last_name: 'Rahman',
    doctor_code: 'DR-14',
    department: 'dept-1',
    status: 'active',
  };
  assert.deepEqual(getDoctorProfileRowState(eligibleEmployee, profile), {
    kind: 'profile',
    name: 'Dr. Amina Rahman',
    doctorCode: 'DR-14',
    departmentId: 'dept-1',
    status: 'active',
  });
});

test('successful profile creation refreshes staff and profile state', async () => {
  const calls = [];
  const payload = { employee: 'employee-1' };
  const result = await createDoctorProfileAndRefresh(
    payload,
    async (submitted) => { calls.push(['create', submitted]); return { id: 'doctor-1' }; },
    async () => { calls.push(['refresh']); }
  );
  assert.deepEqual(result, { id: 'doctor-1' });
  assert.deepEqual(calls, [['create', payload], ['refresh']]);
});

test('Appointment options include the newly created active Doctor and omit inactive profiles', () => {
  assert.deepEqual(toActiveDoctorOptions([
    { id: 'doctor-1', first_name: 'Amina', last_name: 'Rahman', doctor_code: 'DR-14', status: 'active' },
    { id: 'doctor-2', first_name: 'Inactive', last_name: 'Doctor', doctor_code: 'DR-15', status: 'inactive' },
  ]), [{ id: 'doctor-1', label: 'Dr. Amina Rahman (DR-14)' }]);
});

test('Appointment dropdown exposes loading, empty and error states', () => {
  assert.equal(doctorDropdownPlaceholder({ loading: true, error: false, doctors: [] }), 'Loading active doctors...');
  assert.equal(doctorDropdownPlaceholder({ loading: false, error: false, doctors: [] }), 'No active doctors available');
  assert.equal(doctorDropdownPlaceholder({ loading: false, error: true, doctors: [] }), 'Unable to load active doctors');
  assert.equal(
    doctorDropdownPlaceholder({
      loading: false,
      error: false,
      doctors: [{ id: 'doctor-1', label: 'Dr. Amina Rahman (DR-14)' }],
    }),
    'Select Doctor...'
  );
});
