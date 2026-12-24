import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { CheckCircle2, ClipboardList, Copy, Eye, FileText, FlaskConical, FolderKanban, KeyRound, Pencil, Plus, RefreshCw, Search, Send, ShieldCheck, TestTube2, Trash2, XCircle } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface TestOrderItem {
  id: string;
  diagnostic_test: string | null;
  manual_test_name: string;
  manual_test_details: string;
  test_name: string;
  test_code: string;
  price_at_order: string | null;
  status: 'ordered' | 'sample_collected' | 'processing' | 'completed' | 'cancelled';
  sample_collected_at: string | null;
}

interface TestOrder {
  id: string;
  patient: string;
  patient_name: string;
  patient_visit: string | null;
  visit_number: string | null;
  source_type: 'internal_prescription' | 'external_prescription' | 'self_request';
  status: 'pending' | 'sample_collected' | 'processing' | 'completed' | 'cancelled';
  created_at: string;
  items: TestOrderItem[];
}

interface DiagnosticReport {
  id: string;
  hospital_id: string;
  test_order: string;
  report_number: string;
  summary: string;
  status: 'draft' | 'ready_for_verification' | 'verified' | 'rejected';
  verified_by_hospital_user_id: string | null;
  verified_at: string | null;
  released_at: string | null;
  rejection_reason?: string;
  rejected_by_hospital_user_id?: string | null;
  rejected_at?: string | null;
  file_url: string;
}

interface TestResult {
  id: string;
  hospital_id: string;
  test_order_item: string;
  entered_by_hospital_user_id: string | null;
  parameter_name: string;
  result_value: string;
  unit: string;
  reference_range: string;
  flag: 'normal' | 'high' | 'low' | 'critical';
}

interface TestCategory {
  id: string;
  hospital_id: string;
  name: string;
  is_active: boolean;
}

interface DiagnosticTest {
  id: string;
  hospital_id: string;
  category: string;
  category_name: string;
  test_code: string;
  name: string;
  price: string;
  sample_type: string;
  turnaround_hours: number;
  is_active: boolean;
}

interface PatientOption {
  id: string;
  patient_number: string;
  first_name: string;
  last_name: string;
  phone: string;
}

interface StagedOrderItem {
  key: string;
  mode: 'catalog' | 'manual';
  diagnostic_test?: string;
  label: string;
  price?: string;
  manual_test_name?: string;
  manual_test_details?: string;
}

export const DiagnosticPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId, activeEmployment, isPlatformSuperAdmin } = useAuth();
  const [orders, setOrders] = useState<TestOrder[]>([]);
  const [reports, setReports] = useState<DiagnosticReport[]>([]);
  const [categories, setCategories] = useState<TestCategory[]>([]);
  const [diagnosticTests, setDiagnosticTests] = useState<DiagnosticTest[]>([]);
  const [patients, setPatients] = useState<PatientOption[]>([]);
  const [patientsUnavailable, setPatientsUnavailable] = useState(false);
  const [loading, setLoading] = useState(true);

  // Phase 2: Order Creation (External Prescription / Self Request)
  const [orderTab, setOrderTab] = useState<'none' | 'external_prescription' | 'self_request'>('none');
  const [orderPatientSearch, setOrderPatientSearch] = useState('');
  const [orderPatientId, setOrderPatientId] = useState('');
  const [extDoctorName, setExtDoctorName] = useState('');
  const [extHospitalName, setExtHospitalName] = useState('');
  const [extRxReference, setExtRxReference] = useState('');
  const [extRxFileUrl, setExtRxFileUrl] = useState('');
  const [itemEntryMode, setItemEntryMode] = useState<'catalog' | 'manual'>('catalog');
  const [selectedCatalogTestId, setSelectedCatalogTestId] = useState('');
  const [manualTestName, setManualTestName] = useState('');
  const [manualTestDetails, setManualTestDetails] = useState('');
  const [stagedItems, setStagedItems] = useState<StagedOrderItem[]>([]);
  const [submittingOrder, setSubmittingOrder] = useState(false);

  // Phase 2: Recorded Results Viewer
  const [selectedResultOrder, setSelectedResultOrder] = useState<TestOrder | null>(null);
  const [allResults, setAllResults] = useState<TestResult[]>([]);
  const [resultsLoading, setResultsLoading] = useState(false);
  const [resultsError, setResultsError] = useState<string | null>(null);

  // Catalog Management state
  const [catSearch, setCatSearch] = useState('');
  const [editingCategory, setEditingCategory] = useState<TestCategory | null>(null);
  const [catName, setCatName] = useState('');
  const [catActive, setCatActive] = useState(true);
  const [submittingCategory, setSubmittingCategory] = useState(false);

  const [testSearch, setTestSearch] = useState('');
  const [testCategoryFilter, setTestCategoryFilter] = useState('all');
  const [testStatusFilter, setTestStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [editingTest, setEditingTest] = useState<DiagnosticTest | null>(null);
  const [testCategoryId, setTestCategoryId] = useState('');
  const [testCode, setTestCode] = useState('');
  const [testName, setTestName] = useState('');
  const [testPrice, setTestPrice] = useState('0.00');
  const [testSampleType, setTestSampleType] = useState('Blood');
  const [testTurnaroundHours, setTestTurnaroundHours] = useState(24);
  const [testActive, setTestActive] = useState(true);
  const [submittingTest, setSubmittingTest] = useState(false);
  const [filters, setFilters] = useState({
    status: '',
    date_from: '',
    date_to: '',
    patient: '',
    patient_visit: '',
    source_type: '',
  });
  const [appliedFilters, setAppliedFilters] = useState(filters);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Result entry state
  const [resultItemId, setResultItemId] = useState('');
  const [paramName, setParamName] = useState('Hemoglobin');
  const [resultValue, setResultValue] = useState('13.8');
  const [unit, setUnit] = useState('g/dL');
  const [refRange, setRefRange] = useState('12.0-16.0');
  const [flag, setFlag] = useState('normal');

  // Report creation & Phase 3 Report Lifecycle state
  const [reportOrderId, setReportOrderId] = useState('');
  const [reportSummary, setReportSummary] = useState('All diagnostic parameters reviewed.');
  const [reportFileUrl, setReportFileUrl] = useState('');
  const [reportSearch, setReportSearch] = useState('');
  const [reportStatusFilter, setReportStatusFilter] = useState<'all' | DiagnosticReport['status']>('all');
  const [reportReleaseFilter, setReportReleaseFilter] = useState<'all' | 'released' | 'awaiting_settlement' | 'unreleased'>('all');
  const [submittingReportActionId, setSubmittingReportActionId] = useState<string | null>(null);
  const [submittingItemId, setSubmittingItemId] = useState<string | null>(null);
  const [submittingResult, setSubmittingResult] = useState(false);
  const [cancelOrder, setCancelOrder] = useState<TestOrder | null>(null);
  const [cancelOrderReason, setCancelOrderReason] = useState('');
  const [submittingOrderCancel, setSubmittingOrderCancel] = useState(false);
  const [rejectReportTarget, setRejectReportTarget] = useState<DiagnosticReport | null>(null);
  const [rejectReportReason, setRejectReportReason] = useState('');
  const [submittingReportReject, setSubmittingReportReject] = useState(false);
  const [issuedTokenInfo, setIssuedTokenInfo] = useState<{
    reportId: string;
    reportNumber: string;
    access_token: string;
    expires_at: string;
    access_path: string;
  } | null>(null);
  const [copiedToken, setCopiedToken] = useState(false);
  const [deliveryReport, setDeliveryReport] = useState<DiagnosticReport | null>(null);
  const [deliveryMethod, setDeliveryMethod] = useState<'digital' | 'printed'>('digital');
  const [deliveryTo, setDeliveryTo] = useState('');
  const [deliveryNotes, setDeliveryNotes] = useState('');
  const [submittingDelivery, setSubmittingDelivery] = useState(false);
  const [historicalDeliveries, setHistoricalDeliveries] = useState<
    Record<
      string,
      Array<{
        id: string;
        report: string;
        method: string;
        delivered_to: string;
        delivered_at: string;
        notes: string;
      }>
    >
  >({});

  const role = isPlatformSuperAdmin ? 'platform_admin' : activeEmployment?.role;
  const canManageCatalog = role === 'platform_admin' || role === 'hospital_admin';
  const canCreateOrders =
    role === 'platform_admin' ||
    role === 'hospital_admin' ||
    role === 'lab_technician' ||
    role === 'doctor' ||
    role === 'receptionist';
  const canCollectSamples = role === 'platform_admin' || role === 'hospital_admin' || role === 'lab_technician' || role === 'nurse';
  const canProcessItems = role === 'platform_admin' || role === 'hospital_admin' || role === 'lab_technician';
  const canCancelOrders = canProcessItems;
  const canManageReports = role === 'platform_admin' || role === 'hospital_admin' || role === 'lab_technician';
  const canSubmitReport = canManageReports;
  const canVerifyReports = role === 'platform_admin' || role === 'hospital_admin' || role === 'doctor';
  const canRejectReports = canVerifyReports;
  const canManageTokens = role === 'platform_admin' || role === 'hospital_admin' || role === 'doctor';
  const canRecordDelivery =
    role === 'platform_admin' ||
    role === 'hospital_admin' ||
    role === 'lab_technician' ||
    role === 'doctor' ||
    role === 'receptionist';

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const loadSeqRef = useRef(0);
  const resultsSeqRef = useRef(0);

  // Reset all hospital-scoped state when switching activeHospitalId and invalidate in-flight requests
  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    loadSeqRef.current += 1;
    resultsSeqRef.current += 1;

    setOrders([]);
    setReports([]);
    setCategories([]);
    setDiagnosticTests([]);
    setPatients([]);
    setPatientsUnavailable(false);

    setOrderTab('none');
    setOrderPatientId('');
    setOrderPatientSearch('');
    setExtDoctorName('');
    setExtHospitalName('');
    setExtRxReference('');
    setExtRxFileUrl('');
    setItemEntryMode('catalog');
    setSelectedCatalogTestId('');
    setManualTestName('');
    setManualTestDetails('');
    setStagedItems([]);

    setSelectedResultOrder(null);
    setAllResults([]);
    setResultsError(null);
    setResultsLoading(false);

    setCatSearch('');
    setEditingCategory(null);
    setCatName('');
    setCatActive(true);

    setTestSearch('');
    setTestCategoryFilter('all');
    setTestStatusFilter('all');
    setEditingTest(null);
    setTestCategoryId('');
    setTestCode('');
    setTestName('');
    setTestPrice('0.00');
    setTestSampleType('Blood');
    setTestTurnaroundHours(24);
    setTestActive(true);

    setResultItemId('');
    setReportOrderId('');
    setReportFileUrl('');
    setReportSearch('');
    setReportStatusFilter('all');
    setReportReleaseFilter('all');
    setSubmittingReportActionId(null);
    setCancelOrder(null);
    setCancelOrderReason('');
    setSubmittingOrderCancel(false);
    setRejectReportTarget(null);
    setRejectReportReason('');
    setSubmittingReportReject(false);
    setIssuedTokenInfo(null);
    setCopiedToken(false);
    setDeliveryReport(null);
    setDeliveryMethod('digital');
    setDeliveryTo('');
    setDeliveryNotes('');
    setHistoricalDeliveries({});
    setError(null);
    setSuccess(null);
  }, [activeHospitalId]);

  const loadResultsForHospital = useCallback(async () => {
    if (!activeHospitalId) return;
    const requestHospitalId = activeHospitalId;
    const seq = ++resultsSeqRef.current;
    setResultsLoading(true);
    setResultsError(null);
    try {
      const res = await apiFetch<TestResult[] | { results: TestResult[] }>(
        '/api/diagnostic/test-results/',
        { method: 'GET' },
        { hospitalId: requestHospitalId }
      );
      if (activeHospitalIdRef.current !== requestHospitalId || resultsSeqRef.current !== seq) return;
      setAllResults(unwrapList(res));
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId || resultsSeqRef.current !== seq) return;
      setResultsError(err instanceof Error ? err.message : 'Failed to load test results.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId && resultsSeqRef.current === seq) {
        setResultsLoading(false);
      }
    }
  }, [activeHospitalId]);

  const loadData = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    const requestHospitalId = activeHospitalId;
    const seq = ++loadSeqRef.current;
    setLoading(true);
    setError(null);
    setPatientsUnavailable(false);
    try {
      const query = new URLSearchParams();
      Object.entries(appliedFilters).forEach(([key, value]) => {
        if (value.trim()) query.set(key, value.trim());
      });
      const queryString = query.toString();
      const orderPath = `/api/diagnostic/test-orders/${queryString ? `?${queryString}` : ''}`;
      let patientsRejected = false;
      const [oRes, rRes, cRes, tRes, resList, pRes, delivRes] = await Promise.all([
        apiFetch<TestOrder[] | { results: TestOrder[] }>(orderPath, { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<DiagnosticReport[] | { results: DiagnosticReport[] }>('/api/diagnostic/diagnostic-reports/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<TestCategory[] | { results: TestCategory[] }>('/api/diagnostic/test-categories/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<DiagnosticTest[] | { results: DiagnosticTest[] }>('/api/diagnostic/diagnostic-tests/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<TestResult[] | { results: TestResult[] }>('/api/diagnostic/test-results/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<PatientOption[] | { results: PatientOption[] }>('/api/diagnostic/test-orders/patient-lookup/', { method: 'GET' }, { hospitalId: requestHospitalId }).catch(() => {
          patientsRejected = true;
          return [] as PatientOption[];
        }),
        apiFetch<
          | Array<{ id: string; report: string; method: string; delivered_to: string; delivered_at: string; notes: string }>
          | { results: Array<{ id: string; report: string; method: string; delivered_to: string; delivered_at: string; notes: string }> }
        >('/api/diagnostic/report-deliveries/', { method: 'GET' }, { hospitalId: requestHospitalId }).catch(() => []),
      ]);
      if (activeHospitalIdRef.current !== requestHospitalId || loadSeqRef.current !== seq) return;
      setPatientsUnavailable(patientsRejected);
      const nextOrders = unwrapList(oRes);
      setOrders(nextOrders);
      setReports(unwrapList(rRes));
      const catList = unwrapList(cRes);
      setCategories(catList);
      const testList = unwrapList(tRes);
      setDiagnosticTests(testList);
      setAllResults(unwrapList(resList));
      setPatients(unwrapList(pRes));
      const delivList = unwrapList(delivRes);
      const groupedDeliveries: Record<string, typeof delivList> = {};
      for (const d of delivList) {
        if (!groupedDeliveries[d.report]) groupedDeliveries[d.report] = [];
        groupedDeliveries[d.report].push(d);
      }
      setHistoricalDeliveries(groupedDeliveries);
      if (catList.length > 0) {
        setTestCategoryId((prev) => prev || catList[0].id);
      }
      if (testList.length > 0) {
        const firstActive = testList.find((t) => t.is_active) ?? testList[0];
        setSelectedCatalogTestId((prev) => prev || firstActive.id);
      }
      setSelectedResultOrder((prev) =>
        prev ? nextOrders.find((o) => o.id === prev.id) ?? null : null
      );
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId || loadSeqRef.current !== seq) return;
      setError(err instanceof Error ? err.message : 'Failed to load diagnostic orders.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId && loadSeqRef.current === seq) {
        setLoading(false);
      }
    }
  }, [activeHospitalId, appliedFilters]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const filteredCategories = useMemo(() => {
    const q = catSearch.trim().toLowerCase();
    if (!q) return categories;
    return categories.filter((c) => c.name.toLowerCase().includes(q));
  }, [categories, catSearch]);

  const filteredTests = useMemo(() => {
    const q = testSearch.trim().toLowerCase();
    return diagnosticTests.filter((t) => {
      if (testCategoryFilter !== 'all' && t.category !== testCategoryFilter) return false;
      if (testStatusFilter === 'active' && !t.is_active) return false;
      if (testStatusFilter === 'inactive' && t.is_active) return false;
      if (!q) return true;
      return t.name.toLowerCase().includes(q) || t.test_code.toLowerCase().includes(q);
    });
  }, [diagnosticTests, testSearch, testCategoryFilter, testStatusFilter]);

  const resetCategoryForm = () => {
    setEditingCategory(null);
    setCatName('');
    setCatActive(true);
  };

  const handleSaveCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingCategory) return;
    const trimmed = catName.trim();
    if (!trimmed) {
      setError('Category name is required.');
      return;
    }
    setSubmittingCategory(true);
    setError(null);
    setSuccess(null);
    try {
      if (editingCategory) {
        await apiFetch<TestCategory>(
          `/api/diagnostic/test-categories/${editingCategory.id}/`,
          {
            method: 'PATCH',
            body: JSON.stringify({ name: trimmed, is_active: catActive }),
          },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Category '${trimmed}' updated.`);
      } else {
        const created = await apiFetch<TestCategory>(
          '/api/diagnostic/test-categories/',
          {
            method: 'POST',
            body: JSON.stringify({
              hospital_id: activeHospitalId,
              name: trimmed,
              is_active: catActive,
            }),
          },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Category '${created.name}' created.`);
        setTestCategoryId(created.id);
      }
      resetCategoryForm();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save test category.');
    } finally {
      setSubmittingCategory(false);
    }
  };

  const resetTestForm = () => {
    setEditingTest(null);
    setTestCode('');
    setTestName('');
    setTestPrice('0.00');
    setTestSampleType('Blood');
    setTestTurnaroundHours(24);
    setTestActive(true);
  };

  const handleSaveDiagnosticTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingTest) return;
    if (!testCategoryId || !testCode.trim() || !testName.trim() || !testSampleType.trim()) {
      setError('Category, test code, test name, and sample type are required.');
      return;
    }
    const priceNum = Number(testPrice);
    const hoursNum = Number(testTurnaroundHours);
    if (Number.isNaN(priceNum) || priceNum < 0) {
      setError('Test price must be a valid non-negative number.');
      return;
    }
    if (!Number.isInteger(hoursNum) || hoursNum <= 0) {
      setError('Turnaround hours must be a positive whole number.');
      return;
    }

    setSubmittingTest(true);
    setError(null);
    setSuccess(null);
    const payload = {
      hospital_id: activeHospitalId,
      category: testCategoryId,
      test_code: testCode.trim(),
      name: testName.trim(),
      price: priceNum.toFixed(2),
      sample_type: testSampleType.trim(),
      turnaround_hours: hoursNum,
      is_active: testActive,
    };
    try {
      if (editingTest) {
        await apiFetch<DiagnosticTest>(
          `/api/diagnostic/diagnostic-tests/${editingTest.id}/`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Diagnostic test '${payload.name}' updated.`);
      } else {
        await apiFetch<DiagnosticTest>(
          '/api/diagnostic/diagnostic-tests/',
          { method: 'POST', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Diagnostic test '${payload.name}' created.`);
      }
      resetTestForm();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save diagnostic test.');
    } finally {
      setSubmittingTest(false);
    }
  };

  const filteredOrderPatients = useMemo(() => {
    const q = orderPatientSearch.trim().toLowerCase();
    if (!q) return patients;
    return patients.filter(
      (p) =>
        `${p.first_name} ${p.last_name}`.toLowerCase().includes(q) ||
        p.patient_number.toLowerCase().includes(q) ||
        p.phone.toLowerCase().includes(q)
    );
  }, [patients, orderPatientSearch]);

  const handleAddStagedItem = () => {
    setError(null);
    if (itemEntryMode === 'catalog') {
      const test = diagnosticTests.find((t) => t.id === selectedCatalogTestId);
      if (!test) {
        setError('Select an active catalog diagnostic test to add.');
        return;
      }
      setStagedItems((prev) => [
        ...prev,
        {
          key: `cat-${test.id}-${Date.now()}`,
          mode: 'catalog',
          diagnostic_test: test.id,
          label: `${test.name} (${test.test_code})`,
          price: test.price,
        },
      ]);
    } else {
      const trimmedName = manualTestName.trim();
      if (!trimmedName) {
        setError('Manual test name is required.');
        return;
      }
      setStagedItems((prev) => [
        ...prev,
        {
          key: `man-${Date.now()}`,
          mode: 'manual',
          manual_test_name: trimmedName,
          manual_test_details: manualTestDetails.trim(),
          label: trimmedName,
        },
      ]);
      setManualTestName('');
      setManualTestDetails('');
    }
  };

  const handleRemoveStagedItem = (key: string) => {
    setStagedItems((prev) => prev.filter((item) => item.key !== key));
  };

  const handleCreateOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingOrder || orderTab === 'none') return;
    if (!orderPatientId) {
      setError('Select an existing patient before creating an order.');
      return;
    }
    if (stagedItems.length === 0) {
      setError('Add at least one catalog or manual test item to the order.');
      return;
    }
    if (orderTab === 'external_prescription') {
      const hasExternalDetail = [
        extDoctorName,
        extHospitalName,
        extRxReference,
        extRxFileUrl,
      ].some((v) => v.trim().length > 0);
      if (!hasExternalDetail) {
        setError('Provide at least one external prescription detail (doctor, hospital, reference, or file URL).');
        return;
      }
    }

    setSubmittingOrder(true);
    setError(null);
    setSuccess(null);
    try {
      const orderPayload: Record<string, unknown> = {
        hospital_id: activeHospitalId,
        patient: orderPatientId,
        source_type: orderTab,
        items: stagedItems.map((item) =>
          item.mode === 'catalog'
            ? { diagnostic_test: item.diagnostic_test }
            : {
                manual_test_name: item.manual_test_name,
                ...(item.manual_test_details ? { manual_test_details: item.manual_test_details } : {}),
              }
        ),
      };
      if (orderTab === 'external_prescription') {
        orderPayload.external_doctor_name = extDoctorName.trim();
        orderPayload.external_hospital_name = extHospitalName.trim();
        orderPayload.external_prescription_reference = extRxReference.trim();
        orderPayload.external_prescription_file_url = extRxFileUrl.trim();
      }

      await apiFetch<TestOrder>(
        '/api/diagnostic/test-orders/create-with-items/',
        { method: 'POST', body: JSON.stringify(orderPayload) },
        { hospitalId: activeHospitalId }
      );

      setSuccess(
        `${orderTab === 'external_prescription' ? 'External Prescription' : 'Self-Request'} order created with ${stagedItems.length} item(s).`
      );
      setStagedItems([]);
      setExtDoctorName('');
      setExtHospitalName('');
      setExtRxReference('');
      setExtRxFileUrl('');
      setOrderTab('none');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create diagnostic order.');
    } finally {
      setSubmittingOrder(false);
    }
  };

  const handleOpenResultsViewer = async (order: TestOrder) => {
    setSelectedResultOrder(order);
    await loadResultsForHospital();
  };

  const handleCollectSample = async (itemId: string) => {
    if (submittingItemId) return;
    setSubmittingItemId(itemId);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch<TestOrderItem>(
        `/api/diagnostic/test-order-items/${itemId}/collect-sample/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Sample collected.');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to collect sample.');
    } finally {
      setSubmittingItemId(null);
    }
  };

  const handleUpdateItemStatus = async (itemId: string, status: 'completed' | 'cancelled') => {
    if (submittingItemId) return;
    setSubmittingItemId(itemId);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch<TestOrderItem>(
        `/api/diagnostic/test-order-items/${itemId}/`,
        {
          method: 'PATCH',
          body: JSON.stringify({ status }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Test item marked ${status}.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update test item status.');
    } finally {
      setSubmittingItemId(null);
    }
  };

  const handleRecordResult = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !resultItemId || submittingResult) return;
    setSubmittingResult(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch<TestResult>(
        '/api/diagnostic/test-results/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital_id: activeHospitalId,
            test_order_item: resultItemId,
            parameter_name: paramName,
            result_value: resultValue,
            unit,
            reference_range: refRange,
            flag,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Test result saved.');
      setResultItemId('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record test result.');
    } finally {
      setSubmittingResult(false);
    }
  };

  const handleCreateReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !reportOrderId || submittingReportActionId) return;
    setSubmittingReportActionId('create');
    setError(null);
    setSuccess(null);
    try {
      const reportNumber = `DR-${Date.now().toString().slice(-6)}`;
      await apiFetch(
        '/api/diagnostic/diagnostic-reports/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital_id: activeHospitalId,
            test_order: reportOrderId,
            report_number: reportNumber,
            summary: reportSummary,
            ...(reportFileUrl.trim() ? { file_url: reportFileUrl.trim() } : {}),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Diagnostic report ${reportNumber} created.`);
      setReportOrderId('');
      setReportFileUrl('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create diagnostic report.');
    } finally {
      setSubmittingReportActionId(null);
    }
  };

  const handleReportAction = async (reportId: string, action: 'submit-for-verification' | 'verify') => {
    if (!activeHospitalId || submittingReportActionId) return;
    setSubmittingReportActionId(reportId);
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiFetch<DiagnosticReport>(
        `/api/diagnostic/diagnostic-reports/${reportId}/${action}/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      if (action === 'verify') {
        setSuccess(
          updated.released_at
            ? 'Report verified and released (invoice settled).'
            : 'Report verified. Release is awaiting invoice settlement.'
        );
      } else {
        setSuccess('Report submitted for verification.');
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} report.`);
    } finally {
      setSubmittingReportActionId(null);
    }
  };

  const handleCancelOrderSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !cancelOrder || submittingOrderCancel) return;
    if (!cancelOrderReason.trim()) {
      setError('Cancellation reason is required.');
      return;
    }
    setSubmittingOrderCancel(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch<TestOrder>(
        `/api/diagnostic/test-orders/${cancelOrder.id}/cancel/`,
        {
          method: 'POST',
          body: JSON.stringify({ reason: cancelOrderReason.trim() }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Diagnostic test order cancelled.');
      setCancelOrder(null);
      setCancelOrderReason('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel test order.');
    } finally {
      setSubmittingOrderCancel(false);
    }
  };

  const handleRejectReportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !rejectReportTarget || submittingReportReject) return;
    if (!rejectReportReason.trim()) {
      setError('Rejection reason is required.');
      return;
    }
    setSubmittingReportReject(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch<DiagnosticReport>(
        `/api/diagnostic/diagnostic-reports/${rejectReportTarget.id}/reject/`,
        {
          method: 'POST',
          body: JSON.stringify({ reason: rejectReportReason.trim() }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Report ${rejectReportTarget.report_number} rejected.`);
      setRejectReportTarget(null);
      setRejectReportReason('');
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reject diagnostic report.');
    } finally {
      setSubmittingReportReject(false);
    }
  };

  const handleIssueAccessToken = async (report: DiagnosticReport) => {
    if (!activeHospitalId || submittingReportActionId) return;
    setSubmittingReportActionId(report.id);
    setCopiedToken(false);
    setError(null);
    setSuccess(null);
    try {
      const tokenResponse = await apiFetch<{
        access_token: string;
        expires_at: string;
        access_path: string;
      }>(
        `/api/diagnostic/diagnostic-reports/${report.id}/issue-access-token/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setIssuedTokenInfo({
        reportId: report.id,
        reportNumber: report.report_number,
        access_token: tokenResponse.access_token,
        expires_at: tokenResponse.expires_at,
        access_path: tokenResponse.access_path,
      });
      setSuccess(`Access token issued for report ${report.report_number}. Copy it now — it will not be shown again.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to issue report access token.');
    } finally {
      setSubmittingReportActionId(null);
    }
  };

  const handleRevokeAccessTokens = async (report: DiagnosticReport) => {
    if (!activeHospitalId || submittingReportActionId) return;
    setSubmittingReportActionId(report.id);
    setError(null);
    setSuccess(null);
    try {
      const res = await apiFetch<{ revoked_tokens: number }>(
        `/api/diagnostic/diagnostic-reports/${report.id}/revoke-access-tokens/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      if (issuedTokenInfo?.reportId === report.id) {
        setIssuedTokenInfo(null);
        setCopiedToken(false);
      }
      setSuccess(`Revoked ${res.revoked_tokens} active access token(s) for ${report.report_number}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to revoke access tokens.');
    } finally {
      setSubmittingReportActionId(null);
    }
  };

  const handleCopyToken = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedToken(true);
    } catch {
      setError('Unable to copy token automatically. Please copy it manually.');
    }
  };

  const handleRecordDelivery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !deliveryReport || submittingDelivery) return;
    setSubmittingDelivery(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await apiFetch<{
        id: string;
        report: string;
        method: string;
        delivered_to: string;
        delivered_at: string;
        notes: string;
      }>(
        `/api/diagnostic/diagnostic-reports/${deliveryReport.id}/record-delivery/`,
        {
          method: 'POST',
          body: JSON.stringify({
            method: deliveryMethod,
            delivered_to: deliveryTo.trim(),
            notes: deliveryNotes.trim(),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Recorded ${created.method} delivery for report ${deliveryReport.report_number}.`);
      setDeliveryTo('');
      setDeliveryNotes('');
      setDeliveryReport(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record report delivery.');
    } finally {
      setSubmittingDelivery(false);
    }
  };

  const orderById = useMemo(() => {
    const map = new Map<string, TestOrder>();
    orders.forEach((o) => map.set(o.id, o));
    return map;
  }, [orders]);

  const filteredReports = useMemo(() => {
    const q = reportSearch.trim().toLowerCase();
    return reports.filter((r) => {
      if (reportStatusFilter !== 'all' && r.status !== reportStatusFilter) return false;
      const isReleased = Boolean(r.released_at);
      if (reportReleaseFilter === 'released' && !isReleased) return false;
      if (reportReleaseFilter === 'awaiting_settlement' && (r.status !== 'verified' || isReleased)) return false;
      if (reportReleaseFilter === 'unreleased' && isReleased) return false;
      if (!q) return true;
      const order = orderById.get(r.test_order);
      const patientText = (order?.patient_name || order?.patient || '').toLowerCase();
      return (
        r.report_number.toLowerCase().includes(q) ||
        (r.summary || '').toLowerCase().includes(q) ||
        r.test_order.toLowerCase().includes(q) ||
        patientText.includes(q)
      );
    });
  }, [reports, reportSearch, reportStatusFilter, reportReleaseFilter, orderById]);

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Diagnostic & Laboratory"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Diagnostic Orders &amp; Reports</h2>
            <p className="text-[11px] text-[#77778b]">
              Collect samples, perform/decline tests, record results, and verify diagnostic reports.
            </p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadData()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        {/* Phase 2: External Prescription & Self-Request Order Creation */}
        {canCreateOrders && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-4 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-bold text-[13px] text-[#202033]">
                <ClipboardList className="w-4 h-4 text-[#6d4aff]" />
                <span>Create Diagnostic Order (External / Walk-in Self Request)</span>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant={orderTab === 'external_prescription' ? 'primary' : 'outline'}
                  onClick={() => setOrderTab((t) => (t === 'external_prescription' ? 'none' : 'external_prescription'))}
                >
                  External Prescription Order
                </Button>
                <Button
                  size="sm"
                  variant={orderTab === 'self_request' ? 'primary' : 'outline'}
                  onClick={() => setOrderTab((t) => (t === 'self_request' ? 'none' : 'self_request'))}
                >
                  Self Request / Walk-in Order
                </Button>
              </div>
            </div>

            {orderTab !== 'none' && (
              <form onSubmit={handleCreateOrder} className="space-y-4 border-t border-[#eae8f1] pt-3">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
                  <div>
                    <label htmlFor="ord-pat-search" className="block text-[10px] font-semibold text-[#77778b] mb-1">
                      Search Patient
                    </label>
                    <input
                      id="ord-pat-search"
                      value={orderPatientSearch}
                      onChange={(e) => setOrderPatientSearch(e.target.value)}
                      placeholder="Name, ID, or phone..."
                      className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label htmlFor="ord-pat-select" className="block text-[10px] font-semibold text-[#77778b] mb-1">
                      Select Existing Patient *
                    </label>
                    <select
                      id="ord-pat-select"
                      required
                      value={orderPatientId}
                      onChange={(e) => setOrderPatientId(e.target.value)}
                      className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                    >
                      <option value="">
                        {patientsUnavailable
                          ? 'Patient list requires Reception/Doctor/Admin access'
                          : 'Select Patient...'}
                      </option>
                      {filteredOrderPatients.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.first_name} {p.last_name} ({p.patient_number} · {p.phone})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {orderTab === 'external_prescription' && (
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 bg-[#f8f7fb] p-3 rounded-[8px] border border-[#eae8f1]">
                    <input
                      value={extDoctorName}
                      onChange={(e) => setExtDoctorName(e.target.value)}
                      placeholder="External Doctor Name"
                      className="h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                    />
                    <input
                      value={extHospitalName}
                      onChange={(e) => setExtHospitalName(e.target.value)}
                      placeholder="External Hospital / Clinic"
                      className="h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                    />
                    <input
                      value={extRxReference}
                      onChange={(e) => setExtRxReference(e.target.value)}
                      placeholder="Prescription Reference #"
                      className="h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                    />
                    <input
                      value={extRxFileUrl}
                      onChange={(e) => setExtRxFileUrl(e.target.value)}
                      placeholder="Prescription File URL"
                      className="h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                    />
                  </div>
                )}

                {/* Multi-item Builder (Catalog or Manual) */}
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[11px] font-semibold text-[#202033]">Add Test Items:</span>
                    <button
                      type="button"
                      onClick={() => setItemEntryMode('catalog')}
                      className={`px-2.5 py-1 rounded-[6px] text-[11px] font-medium border ${
                        itemEntryMode === 'catalog'
                          ? 'bg-[#6d4aff] text-white border-[#6d4aff]'
                          : 'bg-white text-[#202033] border-[#dad7e8]'
                      }`}
                    >
                      Catalog Test
                    </button>
                    <button
                      type="button"
                      onClick={() => setItemEntryMode('manual')}
                      className={`px-2.5 py-1 rounded-[6px] text-[11px] font-medium border ${
                        itemEntryMode === 'manual'
                          ? 'bg-[#6d4aff] text-white border-[#6d4aff]'
                          : 'bg-white text-[#202033] border-[#dad7e8]'
                      }`}
                    >
                      Manual Test Entry
                    </button>
                  </div>

                  {itemEntryMode === 'catalog' ? (
                    <div className="flex flex-wrap gap-2">
                      <select
                        value={selectedCatalogTestId}
                        onChange={(e) => setSelectedCatalogTestId(e.target.value)}
                        className="flex-1 min-w-[240px] h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                      >
                        <option value="">Select Catalog Diagnostic Test...</option>
                        {diagnosticTests
                          .filter((t) => t.is_active)
                          .map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.name} ({t.test_code}) — {t.price}
                            </option>
                          ))}
                      </select>
                      <Button type="button" size="sm" variant="outline" icon={<Plus className="w-3.5 h-3.5" />} onClick={handleAddStagedItem}>
                        Add Item
                      </Button>
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <input
                        value={manualTestName}
                        onChange={(e) => setManualTestName(e.target.value)}
                        placeholder="Manual test name *"
                        className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
                      />
                      <input
                        value={manualTestDetails}
                        onChange={(e) => setManualTestDetails(e.target.value)}
                        placeholder="Manual test details (optional)"
                        className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
                      />
                      <Button type="button" size="sm" variant="outline" icon={<Plus className="w-3.5 h-3.5" />} onClick={handleAddStagedItem}>
                        Add Manual Item
                      </Button>
                    </div>
                  )}

                  {stagedItems.length > 0 && (
                    <div className="bg-[#f8f7fb] rounded-[8px] p-2.5 space-y-1.5">
                      <p className="text-[10px] font-semibold uppercase text-[#77778b]">
                        Selected Tests ({stagedItems.length})
                      </p>
                      {stagedItems.map((item) => (
                        <div key={item.key} className="flex items-center justify-between text-[12px] bg-white px-3 py-1.5 rounded-[6px] border border-[#eae8f1]">
                          <div>
                            <span className="font-semibold">{item.label}</span>{' '}
                            <span className="text-[11px] text-[#77778b]">
                              {item.mode === 'catalog' ? `· Catalog · ${item.price}` : `· Manual${item.manual_test_details ? ` (${item.manual_test_details})` : ''}`}
                            </span>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleRemoveStagedItem(item.key)}
                            className="text-[#d95766] hover:underline inline-flex items-center gap-1 text-[11px]"
                          >
                            <Trash2 className="w-3 h-3" /> Remove
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex justify-end gap-2">
                  <Button type="button" variant="outline" onClick={() => setOrderTab('none')}>
                    Cancel
                  </Button>
                  <Button type="submit" disabled={submittingOrder || stagedItems.length === 0 || !orderPatientId}>
                    {submittingOrder
                      ? 'Creating Order...'
                      : orderTab === 'external_prescription'
                        ? 'Create External Order'
                        : 'Create Self-Request Order'}
                  </Button>
                </div>
              </form>
            )}
          </div>
        )}

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px]">
            <FlaskConical className="w-4 h-4 text-[#6d4aff]" />
            <span>Test Orders ({orders.length})</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-8 gap-2 p-3 border-b border-[#eae8f1]">
            <select aria-label="Order status filter" value={filters.status} onChange={(e) => setFilters((current) => ({ ...current, status: e.target.value }))} className="h-[36px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">All statuses</option>
              <option value="pending">Pending</option>
              <option value="sample_collected">Sample collected</option>
              <option value="processing">Processing</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
            </select>
            <input aria-label="Orders from date" type="date" value={filters.date_from} onChange={(e) => setFilters((current) => ({ ...current, date_from: e.target.value }))} className="h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input aria-label="Orders to date" type="date" value={filters.date_to} onChange={(e) => setFilters((current) => ({ ...current, date_to: e.target.value }))} className="h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input aria-label="Patient ID filter" value={filters.patient} onChange={(e) => setFilters((current) => ({ ...current, patient: e.target.value }))} placeholder="Patient ID" className="h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input aria-label="Patient visit ID filter" value={filters.patient_visit} onChange={(e) => setFilters((current) => ({ ...current, patient_visit: e.target.value }))} placeholder="Patient visit ID" className="h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <select aria-label="Order source filter" value={filters.source_type} onChange={(e) => setFilters((current) => ({ ...current, source_type: e.target.value }))} className="h-[36px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">All sources</option>
              <option value="internal_prescription">Internal prescription</option>
              <option value="external_prescription">External prescription</option>
              <option value="self_request">Self request</option>
            </select>
            <Button size="sm" onClick={() => setAppliedFilters(filters)}>Apply filters</Button>
            <Button size="sm" variant="outline" onClick={() => {
              const cleared = { status: '', date_from: '', date_to: '', patient: '', patient_visit: '', source_type: '' };
              setFilters(cleared);
              setAppliedFilters(cleared);
            }}>Clear</Button>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading test orders...</div>
          ) : orders.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No diagnostic test orders found.</div>
          ) : (
            <div className="divide-y divide-[#eae8f1]">
              {orders.map((order) => (
                <div key={order.id} className="p-4 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-[12px]">
                      <span className="font-bold text-[#202033]">{order.patient_name || order.patient}</span>
                      <span className="text-[#77778b] ml-2">Visit: {order.visit_number || 'Standalone'}</span>
                      <span className="text-[#77778b] ml-2 font-mono text-[10px]">{order.id}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant={order.status === 'completed' ? 'active' : order.status === 'cancelled' ? 'suspended' : 'neutral'}>{order.status}</Badge>
                      <Button size="sm" variant="outline" icon={<Eye className="w-3 h-3" />} onClick={() => void handleOpenResultsViewer(order)}>View Results</Button>
                      {canManageReports && order.status === 'completed' && <Button size="sm" variant="outline" onClick={() => setReportOrderId(order.id)}>Draft Report</Button>}
                      {canCancelOrders && order.status !== 'completed' && order.status !== 'cancelled' && (
                        <Button
                          size="sm"
                          variant="outline"
                          icon={<XCircle className="w-3 h-3" />}
                          disabled={submittingOrderCancel}
                          onClick={() => {
                            setCancelOrder(order);
                            setCancelOrderReason('');
                          }}
                        >
                          Cancel Order
                        </Button>
                      )}
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-2">
                    {order.items.map((item) => (
                      <div key={item.id} className="flex flex-wrap items-center justify-between gap-2 bg-[#f8f7fb] rounded-[8px] px-3 py-2 text-[12px]">
                        <div>
                          <span className="font-semibold">{item.test_name || 'Unnamed test'}</span>{' '}
                          {item.diagnostic_test ? (
                            <span className="text-[#77778b]">{item.test_code ? `(${item.test_code}) · ` : ''}{item.price_at_order == null ? 'Price unavailable' : item.price_at_order}</span>
                          ) : (
                            <span className="text-[#77778b]">Manually entered · Price unavailable</span>
                          )}
                          {item.manual_test_details && <p className="mt-1 text-[#77778b]">Details: {item.manual_test_details}</p>}
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant={item.status === 'completed' ? 'active' : item.status === 'cancelled' ? 'suspended' : 'inactive'}>
                            {item.status}
                          </Badge>
                          {canCollectSamples && item.status === 'ordered' && (
                            <Button size="sm" variant="outline" icon={<TestTube2 className="w-3 h-3" />} disabled={submittingItemId === item.id} onClick={() => void handleCollectSample(item.id)}>
                              Collect Sample
                            </Button>
                          )}
                          {canProcessItems && item.status !== 'completed' && item.status !== 'cancelled' && (
                            <>
                              <Button size="sm" variant="outline" onClick={() => setResultItemId(item.id)}>
                                Enter Result
                              </Button>
                              <Button size="sm" variant="secondary" icon={<CheckCircle2 className="w-3 h-3" />} disabled={submittingItemId === item.id} onClick={() => void handleUpdateItemStatus(item.id, 'completed')}>
                                Complete
                              </Button>
                              <Button size="sm" variant="outline" icon={<XCircle className="w-3 h-3" />} disabled={submittingItemId === item.id} onClick={() => void handleUpdateItemStatus(item.id, 'cancelled')}>
                                Decline
                              </Button>
                            </>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {cancelOrder && (
          <form onSubmit={handleCancelOrderSubmit} className="bg-white border border-[#f8d7da] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#d95766]">
              Cancel Diagnostic Order ({cancelOrder.patient_name || cancelOrder.id})
            </h3>
            <input
              required
              value={cancelOrderReason}
              onChange={(e) => setCancelOrderReason(e.target.value)}
              placeholder="Cancellation reason *"
              className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
            />
            <div className="flex gap-2">
              <Button type="submit" size="sm" variant="secondary" disabled={submittingOrderCancel || !cancelOrderReason.trim()}>
                {submittingOrderCancel ? 'Cancelling...' : 'Confirm Cancel Order'}
              </Button>
              <Button type="button" size="sm" variant="outline" onClick={() => setCancelOrder(null)}>Close</Button>
            </div>
          </form>
        )}

        {rejectReportTarget && (
          <form onSubmit={handleRejectReportSubmit} className="bg-white border border-[#f8d7da] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#d95766]">
              Reject Report {rejectReportTarget.report_number}
            </h3>
            <input
              required
              value={rejectReportReason}
              onChange={(e) => setRejectReportReason(e.target.value)}
              placeholder="Rejection reason *"
              className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
            />
            <div className="flex gap-2">
              <Button type="submit" size="sm" variant="secondary" disabled={submittingReportReject || !rejectReportReason.trim()}>
                {submittingReportReject ? 'Rejecting...' : 'Confirm Reject Report'}
              </Button>
              <Button type="button" size="sm" variant="outline" onClick={() => setRejectReportTarget(null)}>Close</Button>
            </div>
          </form>
        )}

        {resultItemId && (
          <form onSubmit={handleRecordResult} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">Enter Lab Result for Item {resultItemId}</h3>
            <div className="grid grid-cols-1 sm:grid-cols-5 gap-2">
              <input required value={paramName} onChange={(e) => setParamName(e.target.value)} placeholder="Parameter" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input required value={resultValue} onChange={(e) => setResultValue(e.target.value)} placeholder="Value" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="Unit" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input value={refRange} onChange={(e) => setRefRange(e.target.value)} placeholder="Ref Range" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <select value={flag} onChange={(e) => setFlag(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="normal">Normal</option>
                <option value="high">High</option>
                <option value="low">Low</option>
                <option value="critical">Critical</option>
              </select>
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={submittingResult}>{submittingResult ? 'Saving...' : 'Save Result'}</Button>
              <Button size="sm" variant="outline" onClick={() => setResultItemId('')}>Cancel</Button>
            </div>
          </form>
        )}

        {reportOrderId && (
          <form onSubmit={handleCreateReport} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#202033]">Create Diagnostic Report for Order {reportOrderId}</h3>
            <input required value={reportSummary} onChange={(e) => setReportSummary(e.target.value)} placeholder="Report Summary" className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <div className="flex gap-2">
              <Button type="submit" size="sm">Create Report</Button>
              <Button size="sm" variant="outline" onClick={() => setReportOrderId('')}>Cancel</Button>
            </div>
          </form>
        )}

        {/* Phase 2: Recorded Test Results Viewer */}
        {selectedResultOrder && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#eae8f1] pb-2.5">
              <div>
                <h3 className="text-[13px] font-bold text-[#202033]">
                  Recorded Test Results — {selectedResultOrder.patient_name || selectedResultOrder.patient}
                </h3>
                <p className="text-[11px] text-[#77778b] font-mono">Order: {selectedResultOrder.id}</p>
              </div>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" icon={<RefreshCw className="w-3 h-3" />} onClick={() => void loadResultsForHospital()}>
                  Refresh Results
                </Button>
                <Button size="sm" variant="outline" onClick={() => setSelectedResultOrder(null)}>
                  Close
                </Button>
              </div>
            </div>

            {resultsError && (
              <div className="p-2.5 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">
                {resultsError}
              </div>
            )}

            {resultsLoading ? (
              <div className="p-4 text-center text-[12px] text-[#77778b]">Loading recorded results...</div>
            ) : selectedResultOrder.items.length === 0 ? (
              <div className="p-4 text-center text-[12px] text-[#77778b]">No test items found on this order.</div>
            ) : (
              <div className="space-y-3">
                {selectedResultOrder.items.map((item) => {
                  const itemResults = allResults.filter((r) => r.test_order_item === item.id);
                  return (
                    <div key={item.id} className="border border-[#eae8f1] rounded-[8px] p-3 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-[12px]">
                          <span className="font-semibold text-[#202033]">{item.test_name || 'Unnamed test'}</span>
                          <span className="ml-2 text-[11px] text-[#77778b]">
                            {item.diagnostic_test ? `Catalog${item.test_code ? ` (${item.test_code})` : ''}` : 'Manual Entry'}
                          </span>
                        </div>
                        <Badge variant={item.status === 'completed' ? 'active' : item.status === 'cancelled' ? 'suspended' : 'inactive'}>
                          {item.status}
                        </Badge>
                      </div>

                      {itemResults.length === 0 ? (
                        <p className="text-[11px] text-[#77778b] italic">No results recorded yet for this test item.</p>
                      ) : (
                        <div className="overflow-x-auto">
                          <table className="w-full text-left border-collapse text-[11px]">
                            <thead>
                              <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                                <th className="py-1.5 px-2.5">Parameter</th>
                                <th className="py-1.5 px-2.5">Result</th>
                                <th className="py-1.5 px-2.5">Unit</th>
                                <th className="py-1.5 px-2.5">Reference Range</th>
                                <th className="py-1.5 px-2.5">Flag</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-[#eae8f1]">
                              {itemResults.map((res) => (
                                <tr key={res.id}>
                                  <td className="py-1.5 px-2.5 font-medium">{res.parameter_name}</td>
                                  <td className="py-1.5 px-2.5 font-semibold">{res.result_value}</td>
                                  <td className="py-1.5 px-2.5">{res.unit || '—'}</td>
                                  <td className="py-1.5 px-2.5">{res.reference_range || '—'}</td>
                                  <td className="py-1.5 px-2.5">
                                    <Badge variant={res.flag === 'critical' || res.flag === 'high' ? 'suspended' : res.flag === 'low' ? 'pending' : 'active'}>
                                      {res.flag || 'normal'}
                                    </Badge>
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-bold text-[13px]">
              <FileText className="w-4 h-4 text-[#6d4aff]" />
              <span>Diagnostic Reports ({filteredReports.length} / {reports.length})</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2 top-2" />
                <input
                  value={reportSearch}
                  onChange={(e) => setReportSearch(e.target.value)}
                  placeholder="Search report #, patient..."
                  aria-label="Search diagnostic reports"
                  className="w-44 h-[30px] pl-7 pr-2 rounded-[7px] border border-[#dad7e8] text-[11px]"
                />
              </div>
              <select
                value={reportStatusFilter}
                onChange={(e) => setReportStatusFilter(e.target.value as 'all' | DiagnosticReport['status'])}
                aria-label="Filter reports by verification status"
                className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
              >
                <option value="all">All Verification States</option>
                <option value="draft">Draft</option>
                <option value="ready_for_verification">Ready for Verification</option>
                <option value="verified">Verified</option>
                <option value="rejected">Rejected</option>
              </select>
              <select
                value={reportReleaseFilter}
                onChange={(e) => setReportReleaseFilter(e.target.value as 'all' | 'released' | 'awaiting_settlement' | 'unreleased')}
                aria-label="Filter reports by release status"
                className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
              >
                <option value="all">All Release States</option>
                <option value="released">Released</option>
                <option value="awaiting_settlement">Awaiting Invoice Settlement</option>
                <option value="unreleased">Not Released</option>
              </select>
              <Button size="sm" variant="outline" icon={<RefreshCw className="w-3 h-3" />} onClick={() => void loadData()}>
                Refresh
              </Button>
            </div>
          </div>

          {issuedTokenInfo && canManageTokens && (
            <div className="m-3 p-3 rounded-[10px] bg-[#f5f3ff] border border-[#ddd6fe] space-y-2 text-[12px]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold text-[#202033] flex items-center gap-1.5">
                  <KeyRound className="w-3.5 h-3.5 text-[#6d4aff]" />
                  One-Time Access Token Issued — {issuedTokenInfo.reportNumber}
                </span>
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="outline" icon={<Copy className="w-3 h-3" />} onClick={() => void handleCopyToken(issuedTokenInfo.access_token)}>
                    {copiedToken ? 'Copied' : 'Copy Token'}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => { setIssuedTokenInfo(null); setCopiedToken(false); }}>
                    Dismiss
                  </Button>
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px]">
                <div className="bg-white rounded-[6px] border border-[#e5e0f8] px-2.5 py-1.5 font-mono break-all">
                  Token: {issuedTokenInfo.access_token}
                </div>
                <div className="bg-white rounded-[6px] border border-[#e5e0f8] px-2.5 py-1.5 font-mono break-all">
                  Path: {issuedTokenInfo.access_path} (Expires: {new Date(issuedTokenInfo.expires_at).toLocaleString()})
                </div>
              </div>
            </div>
          )}

          {deliveryReport && canRecordDelivery && (
            <form onSubmit={handleRecordDelivery} className="m-3 p-3 rounded-[10px] bg-[#f8f7fb] border border-[#eae8f1] space-y-2.5 text-[12px]">
              <div className="flex items-center justify-between">
                <span className="font-bold text-[#202033] flex items-center gap-1.5">
                  <Send className="w-3.5 h-3.5 text-[#6d4aff]" />
                  Record Delivery — {deliveryReport.report_number}
                </span>
                <Button type="button" size="sm" variant="outline" onClick={() => setDeliveryReport(null)}>Cancel</Button>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                <select
                  aria-label="Delivery method"
                  value={deliveryMethod}
                  onChange={(e) => setDeliveryMethod(e.target.value as 'digital' | 'printed')}
                  className="h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                >
                  <option value="digital">Digital</option>
                  <option value="printed">Printed</option>
                </select>
                <input
                  value={deliveryTo}
                  onChange={(e) => setDeliveryTo(e.target.value)}
                  placeholder="Delivered to (email, phone, person)"
                  aria-label="Delivered to"
                  className="h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                />
                <input
                  value={deliveryNotes}
                  onChange={(e) => setDeliveryNotes(e.target.value)}
                  placeholder="Optional delivery notes"
                  aria-label="Delivery notes"
                  className="sm:col-span-2 h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                />
              </div>
              <div className="flex justify-end">
                <Button type="submit" size="sm" disabled={submittingDelivery}>
                  {submittingDelivery ? 'Recording...' : 'Confirm Delivery'}
                </Button>
              </div>
            </form>
          )}

          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading diagnostic reports...</div>
          ) : filteredReports.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">
              {reports.length === 0 ? 'No diagnostic reports created yet.' : 'No diagnostic reports match the current filters.'}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Report</th>
                    <th className="py-2.5 px-4">Patient &amp; Order</th>
                    <th className="py-2.5 px-4">Summary</th>
                    <th className="py-2.5 px-4">Verification</th>
                    <th className="py-2.5 px-4">Invoice-Gated Release</th>
                    <th className="py-2.5 px-4">Delivery History</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {filteredReports.map((r) => {
                    const order = orderById.get(r.test_order);
                    const isReleased = Boolean(r.released_at);
                    const isBusy = submittingReportActionId === r.id;
                    const deliveries = historicalDeliveries[r.id] ?? [];
                    return (
                      <tr key={r.id}>
                        <td className="py-2.5 px-4 align-top">
                          <div className="font-mono font-semibold text-[#202033]">{r.report_number}</div>
                          {r.file_url && (
                            <a
                              href={r.file_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-[11px] text-[#6d4aff] hover:underline"
                            >
                              Report File
                            </a>
                          )}
                        </td>
                        <td className="py-2.5 px-4 align-top">
                          <div className="font-medium text-[#202033]">
                            {order?.patient_name || order?.patient || 'Patient'}
                          </div>
                          <div className="text-[11px] text-[#77778b] font-mono">
                            {order?.visit_number ? `Visit ${order.visit_number}` : r.test_order}
                          </div>
                        </td>
                        <td className="py-2.5 px-4 align-top max-w-xs">{r.summary || '—'}</td>
                        <td className="py-2.5 px-4 align-top">
                          <Badge
                            variant={
                              r.status === 'verified'
                                ? 'active'
                                : r.status === 'ready_for_verification'
                                  ? 'pending'
                                  : r.status === 'rejected'
                                    ? 'suspended'
                                    : 'neutral'
                            }
                          >
                            {r.status}
                          </Badge>
                          {r.verified_at && (
                            <div className="text-[10px] text-[#77778b] mt-1">
                              Verified: {new Date(r.verified_at).toLocaleString()}
                            </div>
                          )}
                          {r.rejection_reason && (
                            <div className="text-[11px] text-[#d95766] mt-1">
                              Rejected: {r.rejection_reason}
                            </div>
                          )}
                          {r.rejected_at && (
                            <div className="text-[10px] text-[#77778b] mt-0.5">
                              {new Date(r.rejected_at).toLocaleString()}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-4 align-top">
                          {isReleased ? (
                            <div>
                              <Badge variant="active">Released</Badge>
                              <div className="text-[10px] text-[#77778b] mt-1">
                                {new Date(r.released_at!).toLocaleString()}
                              </div>
                            </div>
                          ) : r.status === 'verified' ? (
                            <div>
                              <Badge variant="pending">Awaiting Invoice Settlement</Badge>
                              <div className="text-[10px] text-[#77778b] mt-1">
                                Releases automatically once invoice is settled.
                              </div>
                            </div>
                          ) : (
                            <Badge variant="neutral">Not Released</Badge>
                          )}
                        </td>
                        <td className="py-2.5 px-4 align-top text-[11px]">
                          {deliveries.length === 0 ? (
                            <span className="text-[#77778b]">—</span>
                          ) : (
                            <div className="space-y-1">
                              {deliveries.map((d) => (
                                <div key={d.id} className="text-[#202033]">
                                  <span className="font-semibold capitalize">{d.method}</span>
                                  {d.delivered_to ? ` → ${d.delivered_to}` : ''}
                                  <div className="text-[10px] text-[#77778b]">
                                    {new Date(d.delivered_at).toLocaleString()}
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-4 align-top text-right">
                          <div className="flex flex-wrap justify-end gap-1.5">
                            {canSubmitReport && (r.status === 'draft' || r.status === 'rejected') && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={isBusy}
                                onClick={() => void handleReportAction(r.id, 'submit-for-verification')}
                              >
                                {isBusy
                                  ? 'Submitting...'
                                  : r.status === 'rejected'
                                    ? 'Resubmit for Verification'
                                    : 'Submit for Verification'}
                              </Button>
                            )}
                            {canVerifyReports && r.status === 'ready_for_verification' && (
                              <Button
                                size="sm"
                                variant="secondary"
                                icon={<ShieldCheck className="w-3 h-3" />}
                                disabled={isBusy}
                                onClick={() => void handleReportAction(r.id, 'verify')}
                              >
                                {isBusy ? 'Verifying...' : 'Verify Report'}
                              </Button>
                            )}
                            {canRejectReports && r.status === 'ready_for_verification' && (
                              <Button
                                size="sm"
                                variant="outline"
                                icon={<XCircle className="w-3 h-3" />}
                                disabled={isBusy || submittingReportReject}
                                onClick={() => {
                                  setRejectReportTarget(r);
                                  setRejectReportReason('');
                                }}
                              >
                                Reject Report
                              </Button>
                            )}
                            {canManageTokens && r.status === 'verified' && isReleased && (
                              <Button
                                size="sm"
                                variant="outline"
                                icon={<KeyRound className="w-3 h-3" />}
                                disabled={isBusy}
                                onClick={() => void handleIssueAccessToken(r)}
                              >
                                Issue Token
                              </Button>
                            )}
                            {canManageTokens && r.status === 'verified' && (
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={isBusy}
                                onClick={() => void handleRevokeAccessTokens(r)}
                              >
                                Revoke Tokens
                              </Button>
                            )}
                            {canRecordDelivery && r.status === 'verified' && isReleased && (
                              <Button
                                size="sm"
                                variant="outline"
                                icon={<Send className="w-3 h-3" />}
                                onClick={() => setDeliveryReport(r)}
                              >
                                Record Delivery
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Phase 1: Diagnostic Catalog Management */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          {/* Category Section */}
          <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm flex flex-col">
            <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-bold text-[13px] text-[#202033]">
                <FolderKanban className="w-4 h-4 text-[#6d4aff]" />
                <span>Test Categories ({filteredCategories.length})</span>
              </div>
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2 top-2" />
                <input
                  value={catSearch}
                  onChange={(e) => setCatSearch(e.target.value)}
                  placeholder="Search..."
                  aria-label="Search test categories"
                  className="w-32 h-[30px] pl-7 pr-2 rounded-[7px] border border-[#dad7e8] text-[11px]"
                />
              </div>
            </div>

            {canManageCatalog && (
              <form onSubmit={handleSaveCategory} className="p-3 bg-[#f8f7fb] border-b border-[#eae8f1] flex flex-col gap-2">
                <div className="flex gap-2">
                  <input
                    required
                    value={catName}
                    onChange={(e) => setCatName(e.target.value)}
                    placeholder={editingCategory ? 'Edit category name' : 'New category name'}
                    aria-label="Category name"
                    className="flex-1 h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                  />
                  <Button type="submit" size="sm" disabled={submittingCategory || !activeHospitalId} icon={<Plus className="w-3.5 h-3.5" />}>
                    {submittingCategory ? 'Saving...' : editingCategory ? 'Update' : 'Add'}
                  </Button>
                </div>
                <div className="flex items-center justify-between text-[11px]">
                  <label className="flex items-center gap-1.5 text-[#202033]">
                    <input type="checkbox" checked={catActive} onChange={(e) => setCatActive(e.target.checked)} />
                    <span>Active</span>
                  </label>
                  {editingCategory && (
                    <button type="button" onClick={resetCategoryForm} className="text-[#6d4aff] hover:underline">
                      Cancel edit
                    </button>
                  )}
                </div>
              </form>
            )}

            {loading ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">Loading categories...</div>
            ) : filteredCategories.length === 0 ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">No test categories found.</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead>
                    <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                      <th className="py-2 px-3">Name</th>
                      <th className="py-2 px-3">Status</th>
                      {canManageCatalog && <th className="py-2 px-3 text-right">Edit</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eae8f1]">
                    {filteredCategories.map((c) => (
                      <tr key={c.id}>
                        <td className="py-2 px-3 font-medium text-[#202033]">{c.name}</td>
                        <td className="py-2 px-3">
                          <Badge variant={c.is_active ? 'active' : 'inactive'}>
                            {c.is_active ? 'Active' : 'Inactive'}
                          </Badge>
                        </td>
                        {canManageCatalog && (
                          <td className="py-2 px-3 text-right">
                            <Button
                              size="sm"
                              variant="outline"
                              icon={<Pencil className="w-3 h-3" />}
                              onClick={() => {
                                setEditingCategory(c);
                                setCatName(c.name);
                                setCatActive(c.is_active);
                              }}
                            >
                              Edit
                            </Button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Diagnostic Test Section */}
          <div className="lg:col-span-2 bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm flex flex-col">
            <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-bold text-[13px] text-[#202033]">
                <FlaskConical className="w-4 h-4 text-[#6d4aff]" />
                <span>Diagnostic Tests Catalog ({filteredTests.length})</span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2 top-2" />
                  <input
                    value={testSearch}
                    onChange={(e) => setTestSearch(e.target.value)}
                    placeholder="Search name or code..."
                    aria-label="Search diagnostic tests"
                    className="w-40 h-[30px] pl-7 pr-2 rounded-[7px] border border-[#dad7e8] text-[11px]"
                  />
                </div>
                <select
                  value={testCategoryFilter}
                  onChange={(e) => setTestCategoryFilter(e.target.value)}
                  aria-label="Filter by category"
                  className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
                >
                  <option value="all">All Categories</option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
                <select
                  value={testStatusFilter}
                  onChange={(e) => setTestStatusFilter(e.target.value as 'all' | 'active' | 'inactive')}
                  aria-label="Filter by test status"
                  className="h-[30px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[11px]"
                >
                  <option value="all">All Statuses</option>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </div>
            </div>

            {canManageCatalog && (
              <form onSubmit={handleSaveDiagnosticTest} className="p-3 bg-[#f8f7fb] border-b border-[#eae8f1] grid grid-cols-1 sm:grid-cols-6 gap-2 items-end">
                <div>
                  <label htmlFor="diag-cat" className="block text-[10px] font-semibold text-[#77778b] mb-1">Category *</label>
                  <select
                    id="diag-cat"
                    required
                    value={testCategoryId}
                    onChange={(e) => setTestCategoryId(e.target.value)}
                    className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                  >
                    <option value="">Select Category...</option>
                    {categories.filter((c) => c.is_active || c.id === testCategoryId).map((c) => (
                      <option key={c.id} value={c.id}>{c.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="diag-code" className="block text-[10px] font-semibold text-[#77778b] mb-1">Code *</label>
                  <input id="diag-code" required value={testCode} onChange={(e) => setTestCode(e.target.value)} placeholder="CBC-01" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
                </div>
                <div className="sm:col-span-2">
                  <label htmlFor="diag-name" className="block text-[10px] font-semibold text-[#77778b] mb-1">Test Name *</label>
                  <input id="diag-name" required value={testName} onChange={(e) => setTestName(e.target.value)} placeholder="Complete Blood Count" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
                </div>
                <div>
                  <label htmlFor="diag-sample" className="block text-[10px] font-semibold text-[#77778b] mb-1">Sample *</label>
                  <input id="diag-sample" required value={testSampleType} onChange={(e) => setTestSampleType(e.target.value)} placeholder="Blood" className="w-full h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
                </div>
                <div className="flex gap-1.5">
                  <div className="w-1/2">
                    <label htmlFor="diag-price" className="block text-[10px] font-semibold text-[#77778b] mb-1">Price *</label>
                    <input id="diag-price" type="number" step="0.01" min={0} required value={testPrice} onChange={(e) => setTestPrice(e.target.value)} className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
                  </div>
                  <div className="w-1/2">
                    <label htmlFor="diag-hours" className="block text-[10px] font-semibold text-[#77778b] mb-1">Hours *</label>
                    <input id="diag-hours" type="number" min={1} required value={testTurnaroundHours} onChange={(e) => setTestTurnaroundHours(Number(e.target.value))} className="w-full h-[34px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]" />
                  </div>
                </div>
                <div className="sm:col-span-6 flex items-center justify-between pt-1">
                  <label className="flex items-center gap-1.5 text-[11px] text-[#202033]">
                    <input type="checkbox" checked={testActive} onChange={(e) => setTestActive(e.target.checked)} />
                    <span>Active</span>
                  </label>
                  <div className="flex gap-2">
                    {editingTest && (
                      <Button type="button" size="sm" variant="outline" onClick={resetTestForm}>
                        Cancel Edit
                      </Button>
                    )}
                    <Button type="submit" size="sm" disabled={submittingTest || !activeHospitalId || !testCategoryId}>
                      {submittingTest ? 'Saving...' : editingTest ? 'Update Test' : 'Add Test'}
                    </Button>
                  </div>
                </div>
              </form>
            )}

            {loading ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">Loading diagnostic tests...</div>
            ) : filteredTests.length === 0 ? (
              <div className="p-6 text-center text-[12px] text-[#77778b]">No diagnostic tests match the current filters.</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead>
                    <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                      <th className="py-2 px-3">Code</th>
                      <th className="py-2 px-3">Test</th>
                      <th className="py-2 px-3">Category</th>
                      <th className="py-2 px-3">Sample / TAT</th>
                      <th className="py-2 px-3">Price</th>
                      <th className="py-2 px-3">Status</th>
                      {canManageCatalog && <th className="py-2 px-3 text-right">Edit</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#eae8f1]">
                    {filteredTests.map((t) => (
                      <tr key={t.id}>
                        <td className="py-2 px-3 font-mono font-semibold">{t.test_code}</td>
                        <td className="py-2 px-3 font-medium text-[#202033]">{t.name}</td>
                        <td className="py-2 px-3">{t.category_name}</td>
                        <td className="py-2 px-3 text-[11px]">{t.sample_type} · {t.turnaround_hours}h</td>
                        <td className="py-2 px-3 font-semibold">{t.price}</td>
                        <td className="py-2 px-3">
                          <Badge variant={t.is_active ? 'active' : 'inactive'}>
                            {t.is_active ? 'Active' : 'Inactive'}
                          </Badge>
                        </td>
                        {canManageCatalog && (
                          <td className="py-2 px-3 text-right">
                            <Button
                              size="sm"
                              variant="outline"
                              icon={<Pencil className="w-3 h-3" />}
                              onClick={() => {
                                setEditingTest(t);
                                setTestCategoryId(t.category);
                                setTestCode(t.test_code);
                                setTestName(t.name);
                                setTestPrice(t.price);
                                setTestSampleType(t.sample_type);
                                setTestTurnaroundHours(t.turnaround_hours);
                                setTestActive(t.is_active);
                              }}
                            >
                              Edit
                            </Button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
};
