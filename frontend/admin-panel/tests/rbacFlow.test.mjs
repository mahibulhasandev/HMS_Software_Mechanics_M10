import test from 'node:test';
import assert from 'node:assert/strict';

import {
  resolvePortalsForRole,
  resolveDefaultRoute,
  resolveSidebarUserRole,
  canAccessRoute,
  canManageDoctorsForRole,
} from '../src/services/rbacFlow.js';

test('receptionist resolves clinic, patients, doctors, and diagnostic portals', () => {
  const portals = resolvePortalsForRole('receptionist', false);
  assert.deepEqual(portals, ['clinic', 'patients', 'doctors', 'diagnostic']);
  assert.equal(resolveDefaultRoute(portals, false), '/clinic');
});

test('other department roles keep their scoped portals', () => {
  assert.deepEqual(resolvePortalsForRole('doctor', false), ['doctor', 'diagnostic', 'clinic', 'patients']);
  assert.deepEqual(resolvePortalsForRole('nurse', false), ['diagnostic', 'patients']);
  assert.deepEqual(resolvePortalsForRole('lab_technician', false), ['diagnostic']);
  assert.deepEqual(resolvePortalsForRole('pharmacist', false), ['pharmacy']);
  assert.deepEqual(resolvePortalsForRole('accountant', false), ['accounting']);
  assert.deepEqual(resolvePortalsForRole('hospital_admin', false), [
    'hospital',
    'doctor',
    'clinic',
    'patients',
    'diagnostic',
    'pharmacy',
    'accounting',
  ]);
  assert.equal(resolveDefaultRoute(resolvePortalsForRole(null, false), false), '/unauthorized');
});

test('platform superuser resolves all portals and platform default route', () => {
  const portals = resolvePortalsForRole(null, true);
  assert.equal(portals.includes('platform'), true);
  assert.equal(portals.includes('accounting'), true);
  assert.equal(resolveDefaultRoute(portals, true), '/platform');
});

test('resolveSidebarUserRole reflects activeEmployment role instead of hardcoding HOSPITAL_ADMIN', () => {
  assert.equal(resolveSidebarUserRole({ role: 'receptionist' }, false), 'receptionist');
  assert.equal(resolveSidebarUserRole({ role: 'doctor' }, false), 'doctor');
  assert.equal(resolveSidebarUserRole({ role: 'hospital_admin' }, false), 'hospital_admin');
  assert.equal(resolveSidebarUserRole(null, false), 'general_staff');
  assert.equal(resolveSidebarUserRole({ role: 'receptionist' }, true), 'PLATFORM_SUPER_ADMIN');
});

test('canAccessRoute and canManageDoctorsForRole enforce receptionist read-only directory and diagnostic access', () => {
  assert.equal(canAccessRoute(['receptionist', 'hospital_admin'], 'receptionist', false), true);
  assert.equal(
    canAccessRoute(['lab_technician', 'hospital_admin', 'nurse', 'doctor', 'receptionist'], 'receptionist', false),
    true
  );
  assert.equal(canAccessRoute(['hospital_admin'], 'receptionist', false), false);
  assert.equal(canAccessRoute(['hospital_admin'], 'receptionist', true), true);

  assert.equal(canManageDoctorsForRole('receptionist', false), false);
  assert.equal(canManageDoctorsForRole('doctor', false), false);
  assert.equal(canManageDoctorsForRole('hospital_admin', false), true);
  assert.equal(canManageDoctorsForRole(null, true), true);
});
