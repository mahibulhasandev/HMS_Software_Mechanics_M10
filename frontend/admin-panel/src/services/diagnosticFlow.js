export function buildAtomicOrderPayload({
  hospitalId,
  patientId,
  sourceType,
  externalDetails = {},
  items = [],
}) {
  if (!hospitalId) throw new Error('No active hospital selected.');
  if (!patientId) throw new Error('Select an existing patient before creating an order.');
  if (!Array.isArray(items) || items.length === 0) {
    throw new Error('Add at least one catalog or manual test item to the order.');
  }

  const payload = {
    hospital_id: hospitalId,
    patient: patientId,
    source_type: sourceType,
    items: items.map((item) =>
      item.mode === 'catalog'
        ? { diagnostic_test: item.diagnostic_test }
        : {
            manual_test_name: item.manual_test_name,
            ...(item.manual_test_details ? { manual_test_details: item.manual_test_details } : {}),
          }
    ),
  };

  if (sourceType === 'external_prescription') {
    const ext = {
      external_doctor_name: (externalDetails.external_doctor_name || '').trim(),
      external_hospital_name: (externalDetails.external_hospital_name || '').trim(),
      external_prescription_reference: (externalDetails.external_prescription_reference || '').trim(),
      external_prescription_file_url: (externalDetails.external_prescription_file_url || '').trim(),
    };
    if (!Object.values(ext).some(Boolean)) {
      throw new Error('Provide at least one external prescription detail.');
    }
    Object.assign(payload, ext);
  }

  return payload;
}

export function getReportReleaseState(report) {
  if (report.released_at) return 'released';
  if (report.status === 'verified') return 'awaiting_settlement';
  return 'unreleased';
}

export function groupDeliveriesByReport(deliveries = []) {
  const grouped = {};
  for (const d of deliveries) {
    if (!grouped[d.report]) grouped[d.report] = [];
    grouped[d.report].push(d);
  }
  return grouped;
}

export function matchResultsForOrderItem(results = [], itemId) {
  return results.filter((r) => r.test_order_item === itemId);
}

export function getDiagnosticRolePermissions(role) {
  return {
    canManageCatalog: role === 'platform_admin' || role === 'hospital_admin',
    canCreateOrders:
      role === 'platform_admin' ||
      role === 'hospital_admin' ||
      role === 'lab_technician' ||
      role === 'doctor' ||
      role === 'receptionist',
    canVerifyReports: role === 'platform_admin' || role === 'hospital_admin' || role === 'doctor',
    canManageTokens: role === 'platform_admin' || role === 'hospital_admin' || role === 'doctor',
    canRecordDelivery:
      role === 'platform_admin' ||
      role === 'hospital_admin' ||
      role === 'lab_technician' ||
      role === 'doctor' ||
      role === 'receptionist',
  };
}
