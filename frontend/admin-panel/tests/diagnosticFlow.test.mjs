import assert from 'node:assert/strict';
import test from 'node:test';

import {
  buildAtomicOrderPayload,
  getDiagnosticRolePermissions,
  getReportReleaseState,
  groupDeliveriesByReport,
  matchResultsForOrderItem,
} from '../src/services/diagnosticFlow.js';

test('buildAtomicOrderPayload builds external_prescription payload with catalog + manual items', () => {
  const payload = buildAtomicOrderPayload({
    hospitalId: 'hosp-a',
    patientId: 'pat-1',
    sourceType: 'external_prescription',
    externalDetails: { external_doctor_name: 'Dr. Khan' },
    items: [
      { mode: 'catalog', diagnostic_test: 'test-1' },
      { mode: 'manual', manual_test_name: 'Custom CRP', manual_test_details: 'Fasting' },
    ],
  });
  assert.equal(payload.source_type, 'external_prescription');
  assert.equal(payload.external_doctor_name, 'Dr. Khan');
  assert.deepEqual(payload.items, [
    { diagnostic_test: 'test-1' },
    { manual_test_name: 'Custom CRP', manual_test_details: 'Fasting' },
  ]);
});

test('buildAtomicOrderPayload rejects empty items and missing external details', () => {
  assert.throws(
    () =>
      buildAtomicOrderPayload({
        hospitalId: 'hosp-a',
        patientId: 'pat-1',
        sourceType: 'self_request',
        items: [],
      }),
    /at least one catalog or manual test item/
  );
  assert.throws(
    () =>
      buildAtomicOrderPayload({
        hospitalId: 'hosp-a',
        patientId: 'pat-1',
        sourceType: 'external_prescription',
        items: [{ mode: 'catalog', diagnostic_test: 'test-1' }],
      }),
    /external prescription detail/
  );
});

test('getReportReleaseState distinguishes unreleased, awaiting settlement, and released', () => {
  assert.equal(getReportReleaseState({ status: 'draft', released_at: null }), 'unreleased');
  assert.equal(getReportReleaseState({ status: 'verified', released_at: null }), 'awaiting_settlement');
  assert.equal(
    getReportReleaseState({ status: 'verified', released_at: '2026-12-14T10:00:00Z' }),
    'released'
  );
});

test('groupDeliveriesByReport and matchResultsForOrderItem map records accurately', () => {
  const grouped = groupDeliveriesByReport([
    { id: 'd1', report: 'rep-1', method: 'digital' },
    { id: 'd2', report: 'rep-1', method: 'printed' },
    { id: 'd3', report: 'rep-2', method: 'digital' },
  ]);
  assert.equal(grouped['rep-1'].length, 2);
  assert.equal(grouped['rep-2'].length, 1);

  const matched = matchResultsForOrderItem(
    [
      { id: 'r1', test_order_item: 'item-1', parameter_name: 'Hb' },
      { id: 'r2', test_order_item: 'item-2', parameter_name: 'WBC' },
    ],
    'item-1'
  );
  assert.equal(matched.length, 1);
  assert.equal(matched[0].parameter_name, 'Hb');
});

test('getDiagnosticRolePermissions enforces catalog and verifier boundaries', () => {
  const labTech = getDiagnosticRolePermissions('lab_technician');
  assert.equal(labTech.canManageCatalog, false);
  assert.equal(labTech.canCreateOrders, true);
  assert.equal(labTech.canVerifyReports, false);
  assert.equal(labTech.canManageTokens, false);
  assert.equal(labTech.canRecordDelivery, true);

  const doctor = getDiagnosticRolePermissions('doctor');
  assert.equal(doctor.canManageCatalog, false);
  assert.equal(doctor.canVerifyReports, true);
  assert.equal(doctor.canManageTokens, true);

  const admin = getDiagnosticRolePermissions('hospital_admin');
  assert.equal(admin.canManageCatalog, true);
  assert.equal(admin.canVerifyReports, true);
});
