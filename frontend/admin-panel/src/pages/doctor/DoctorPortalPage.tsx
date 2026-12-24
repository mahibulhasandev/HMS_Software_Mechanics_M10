import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  CheckCircle2,
  FileText,
  FlaskConical,
  Pill,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Stethoscope,
} from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface QueueRow {
  task_id: string;
  patient_visit_id: string;
  visit_number: string;
  patient_id: string;
  patient_name: string;
  appointment_id: string | null;
  consultation_id: string | null;
  status: string;
}

interface DoctorRecord {
  id: string;
  employee: string;
  doctor_code: string;
  first_name: string;
  last_name: string;
  consultation_fee: string;
}

interface MedicineOption {
  id: string;
  name: string;
  generic_name: string;
  strength: string;
  unit: string;
  total_stock: number;
}

interface DiagnosticTestOption {
  id: string;
  test_code: string;
  name: string;
  price: string | null;
}

interface DiagnosticItemDraft {
  diagnostic_test?: string;
  manual_test_name?: string;
  manual_test_details?: string;
  label: string;
}

interface DiagnosticReportSummary {
  id: string;
  test_order: string;
  report_number: string;
  summary: string;
  status: 'draft' | 'ready_for_verification' | 'verified' | 'rejected';
  verified_at: string | null;
  released_at: string | null;
  rejection_reason?: string;
  rejected_at?: string | null;
  file_url: string;
}

interface DiagnosticOrderSummary {
  id: string;
  patient: string;
  patient_name?: string;
  visit_number?: string | null;
}

interface ConsultationDetail {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_visit: string;
  complaints: string;
  examination_notes: string;
  advice: string;
  follow_up_date: string | null;
  status: string;
  diagnoses: Array<{
    id: string;
    diagnosis_name: string;
    icd_code: string;
    diagnosis_type: string;
  }>;
  prescriptions: Array<{
    id: string;
    notes: string;
    items: Array<{
      id: string;
      medicine_name: string;
      manual_medicine_name: string;
      manual_medicine_details: string;
      dosage: string;
      frequency: string;
      duration_days: number;
      quantity: number;
    }>;
  }>;
}

export const DoctorPortalPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId, activeEmployment } = useAuth();
  const [queue, setQueue] = useState<QueueRow[]>([]);
  const [doctors, setDoctors] = useState<DoctorRecord[]>([]);
  const [medicines, setMedicines] = useState<MedicineOption[]>([]);
  const [diagTests, setDiagTests] = useState<DiagnosticTestOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [activeConsultation, setActiveConsultation] = useState<ConsultationDetail | null>(null);
  const [complaints, setComplaints] = useState('General clinical evaluation');
  const [examNotes, setExamNotes] = useState('');
  const [advice, setAdvice] = useState('');
  const [followUpDate, setFollowUpDate] = useState('');

  // Diagnosis form
  const [diagnosisName, setDiagnosisName] = useState('');
  const [icdCode, setIcdCode] = useState('');
  const [diagnosisType, setDiagnosisType] = useState<'primary' | 'secondary' | 'provisional'>('primary');

  // Prescription Item form
  const [medicineEntryMode, setMedicineEntryMode] = useState<'catalog' | 'manual'>('catalog');
  const [selectedMedicineId, setSelectedMedicineId] = useState('');
  const [manualMedicineName, setManualMedicineName] = useState('');
  const [manualMedicineDetails, setManualMedicineDetails] = useState('');
  const [dosage, setDosage] = useState('500mg');
  const [frequency, setFrequency] = useState('1-0-1');
  const [durationDays, setDurationDays] = useState(5);
  const [medQuantity, setMedQuantity] = useState(10);
  const [medInstructions, setMedInstructions] = useState('After meals');

  // Diagnostic Test Order form
  const [diagnosticEntryMode, setDiagnosticEntryMode] = useState<'catalog' | 'manual'>('catalog');
  const [selectedTestId, setSelectedTestId] = useState('');
  const [manualTestName, setManualTestName] = useState('');
  const [manualTestDetails, setManualTestDetails] = useState('');
  const [pendingDiagnosticItems, setPendingDiagnosticItems] = useState<DiagnosticItemDraft[]>([]);
  const [diagReports, setDiagReports] = useState<DiagnosticReportSummary[]>([]);
  const [diagOrders, setDiagOrders] = useState<DiagnosticOrderSummary[]>([]);
  const [verifyingReportId, setVerifyingReportId] = useState<string | null>(null);
  const [rejectReportTarget, setRejectReportTarget] = useState<DiagnosticReportSummary | null>(null);
  const [rejectReportReason, setRejectReportReason] = useState('');
  const [rejectingReport, setRejectingReport] = useState(false);

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const queueSeqRef = useRef(0);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    queueSeqRef.current += 1;
    setQueue([]);
    setDoctors([]);
    setMedicines([]);
    setDiagTests([]);
    setDiagReports([]);
    setDiagOrders([]);
    setActiveConsultation(null);
    setVerifyingReportId(null);
    setRejectReportTarget(null);
    setRejectReportReason('');
    setRejectingReport(false);
  }, [activeHospitalId]);

  const loadQueue = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    const requestHospitalId = activeHospitalId;
    const seq = ++queueSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const [qRes, dRes, mRes, tRes, repRes, ordRes] = await Promise.all([
        apiFetch<QueueRow[]>('/api/clinic/doctor-queue/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<DoctorRecord[] | { results: DoctorRecord[] }>('/api/doctors/', { method: 'GET' }, { hospitalId: requestHospitalId }),
        apiFetch<MedicineOption[] | { results: MedicineOption[] }>('/api/pharmacy/prescribing-catalog/', { method: 'GET' }, { hospitalId: requestHospitalId }).catch(() => []),
        apiFetch<DiagnosticTestOption[] | { results: DiagnosticTestOption[] }>('/api/diagnostic/diagnostic-tests/', { method: 'GET' }, { hospitalId: requestHospitalId }).catch(() => []),
        apiFetch<DiagnosticReportSummary[] | { results: DiagnosticReportSummary[] }>('/api/diagnostic/diagnostic-reports/', { method: 'GET' }, { hospitalId: requestHospitalId }).catch(() => []),
        apiFetch<DiagnosticOrderSummary[] | { results: DiagnosticOrderSummary[] }>('/api/diagnostic/test-orders/', { method: 'GET' }, { hospitalId: requestHospitalId }).catch(() => []),
      ]);
      if (activeHospitalIdRef.current !== requestHospitalId || queueSeqRef.current !== seq) return;
      setQueue(qRes);
      setDoctors(unwrapList(dRes));
      setMedicines(unwrapList(mRes));
      setDiagTests(unwrapList(tRes));
      setDiagReports(unwrapList(repRes));
      setDiagOrders(unwrapList(ordRes));
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId || queueSeqRef.current !== seq) return;
      setError(err instanceof Error ? err.message : 'Failed to load doctor queue.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId && queueSeqRef.current === seq) {
        setLoading(false);
      }
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  const loadConsultationDetail = useCallback(
    async (consultationId: string) => {
      if (!activeHospitalId) return;
      try {
        const detail = await apiFetch<ConsultationDetail>(
          `/api/clinic/consultations/${consultationId}/`,
          { method: 'GET' },
          { hospitalId: activeHospitalId }
        );
        setActiveConsultation(detail);
        setComplaints(detail.complaints || '');
        setExamNotes(detail.examination_notes || '');
        setAdvice(detail.advice || '');
        setFollowUpDate(detail.follow_up_date || '');
      } catch (err) {
        setActiveConsultation(null);
        const msg = err instanceof Error ? err.message : 'Failed to load consultation details.';
        if (/not found|no consultation|forbidden|permission/i.test(msg)) {
          setError('This consultation is unavailable or assigned to another doctor.');
        } else {
          setError(msg);
        }
      }
    },
    [activeHospitalId]
  );

  const myDoctor =
    activeEmployment?.role === 'doctor'
      ? doctors.find((d) => d.employee === activeEmployment.id)
      : (doctors.find((d) => d.employee === activeEmployment?.id) ?? doctors[0]);

  const handleStartConsultation = async (row: QueueRow) => {
    if (!activeHospitalId || !myDoctor) {
      setError('No active Doctor profile found for this hospital.');
      return;
    }
    setError(null);
    setSuccess(null);
    try {
      const res = await apiFetch<{ id: string }>(
        '/api/clinic/consultations/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: activeHospitalId,
            doctor: myDoctor.id,
            patient_visit: row.patient_visit_id,
            appointment: row.appointment_id,
            complaints,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Consultation started for ${row.patient_name}.`);
      await Promise.all([loadQueue(), loadConsultationDetail(res.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start consultation.');
    }
  };

  const handleSaveNotes = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !activeConsultation) return;
    setError(null);
    try {
      await apiFetch(
        `/api/clinic/consultations/${activeConsultation.id}/`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            complaints,
            examination_notes: examNotes,
            advice,
            follow_up_date: followUpDate || null,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Consultation notes and follow-up date saved.');
      await loadConsultationDetail(activeConsultation.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update consultation notes.');
    }
  };

  const handleAddDiagnosis = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !activeConsultation || !diagnosisName.trim()) return;
    setError(null);
    try {
      await apiFetch(
        '/api/clinic/diagnoses/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: activeHospitalId,
            consultation: activeConsultation.id,
            diagnosis_name: diagnosisName.trim(),
            icd_code: icdCode.trim(),
            diagnosis_type: diagnosisType,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Diagnosis recorded.');
      setDiagnosisName('');
      setIcdCode('');
      await loadConsultationDetail(activeConsultation.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record diagnosis.');
    }
  };

  const ensurePrescriptionId = async (): Promise<string> => {
    if (!activeHospitalId || !activeConsultation) {
      throw new Error('No active consultation selected.');
    }
    if (activeConsultation.prescriptions.length > 0) {
      return activeConsultation.prescriptions[0].id;
    }
    const created = await apiFetch<{ id: string }>(
      '/api/clinic/prescriptions/',
      {
        method: 'POST',
        body: JSON.stringify({
          hospital: activeHospitalId,
          consultation: activeConsultation.id,
          notes: 'Doctor clinical prescription',
        }),
      },
      { hospitalId: activeHospitalId }
    );
    return created.id;
  };

  const handleAddPrescriptionItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !activeConsultation) return;
    if (medicineEntryMode === 'catalog' && !selectedMedicineId) {
      setError('Select a catalog medicine.');
      return;
    }
    if (medicineEntryMode === 'manual' && !manualMedicineName.trim()) {
      setError('Enter a medicine name.');
      return;
    }
    setError(null);
    setSuccess(null);
    try {
      const prescriptionId = await ensurePrescriptionId();
      await apiFetch(
        '/api/clinic/prescription-items/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: activeHospitalId,
            prescription: prescriptionId,
            ...(medicineEntryMode === 'catalog'
              ? { medicine_id: selectedMedicineId }
              : {
                  manual_medicine_name: manualMedicineName.trim(),
                  manual_medicine_details: manualMedicineDetails.trim(),
                }),
            dosage,
            frequency,
            duration_days: Number(durationDays),
            quantity: Number(medQuantity),
            instructions: medInstructions,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Medicine added to prescription.');
      setSelectedMedicineId('');
      setManualMedicineName('');
      setManualMedicineDetails('');
      await loadConsultationDetail(activeConsultation.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add medicine to prescription.');
    }
  };

  const handleOrderDiagnosticTest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !activeConsultation) return;
    if (!pendingDiagnosticItems.length) {
      setError('Add at least one diagnostic test before creating the order.');
      return;
    }
    setError(null);
    setSuccess(null);
    try {
      const prescriptionId = await ensurePrescriptionId();
      await apiFetch(
        '/api/diagnostic/test-orders/create-with-items/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital_id: activeHospitalId,
            patient: activeConsultation.patient_id,
            patient_visit: activeConsultation.patient_visit,
            source_type: 'internal_prescription',
            internal_prescription: prescriptionId,
            items: pendingDiagnosticItems.map(({ label: _label, ...item }) => item),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Diagnostic order with ${pendingDiagnosticItems.length} item(s) created and linked to PatientVisit.`);
      setPendingDiagnosticItems([]);
      setSelectedTestId('');
      setManualTestName('');
      setManualTestDetails('');
      await loadConsultationDetail(activeConsultation.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to order diagnostic test.');
    }
  };

  const handleAddDiagnosticItem = () => {
    setError(null);
    if (diagnosticEntryMode === 'catalog') {
      const test = diagTests.find((candidate) => candidate.id === selectedTestId);
      if (!test) {
        setError('Select a catalog diagnostic test.');
        return;
      }
      setPendingDiagnosticItems((current) => [
        ...current,
        { diagnostic_test: test.id, label: `${test.name}${test.test_code ? ` (${test.test_code})` : ''}` },
      ]);
      setSelectedTestId('');
      return;
    }
    if (!manualTestName.trim()) {
      setError('Enter a manual diagnostic test name.');
      return;
    }
    setPendingDiagnosticItems((current) => [
      ...current,
      {
        manual_test_name: manualTestName.trim(),
        ...(manualTestDetails.trim() ? { manual_test_details: manualTestDetails.trim() } : {}),
        label: `${manualTestName.trim()} (Manual)`,
      },
    ]);
    setManualTestName('');
    setManualTestDetails('');
  };

  const handleVerifyDiagnosticReport = async (reportId: string) => {
    if (!activeHospitalId || verifyingReportId) return;
    setVerifyingReportId(reportId);
    setError(null);
    setSuccess(null);
    try {
      const updated = await apiFetch<DiagnosticReportSummary>(
        `/api/diagnostic/diagnostic-reports/${reportId}/verify/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess(
        updated.released_at
          ? `Diagnostic report ${updated.report_number} verified and released.`
          : `Diagnostic report ${updated.report_number} verified. Release awaits invoice settlement.`
      );
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to verify diagnostic report.');
    } finally {
      setVerifyingReportId(null);
    }
  };

  const handleRejectDiagnosticReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !rejectReportTarget || rejectingReport) return;
    if (!rejectReportReason.trim()) {
      setError('Rejection reason is required.');
      return;
    }
    setRejectingReport(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch<DiagnosticReportSummary>(
        `/api/diagnostic/diagnostic-reports/${rejectReportTarget.id}/reject/`,
        {
          method: 'POST',
          body: JSON.stringify({ reason: rejectReportReason.trim() }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Diagnostic report ${rejectReportTarget.report_number} rejected.`);
      setRejectReportTarget(null);
      setRejectReportReason('');
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reject diagnostic report.');
    } finally {
      setRejectingReport(false);
    }
  };

  const handleCompleteConsultation = async (consultationId: string) => {
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/clinic/consultations/${consultationId}/complete/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Consultation completed and routed to Diagnostic / Pharmacy / Accounting.');
      if (activeConsultation?.id === consultationId) setActiveConsultation(null);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to complete consultation.');
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Doctor Queue & Consultation"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Doctor Consultation Queue</h2>
            <p className="text-[11px] text-[#77778b]">
              WorkflowTask-backed queue: record diagnosis, prescriptions, diagnostic orders, and route visits.
            </p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadQueue()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center gap-2 font-bold text-[13px]">
            <Stethoscope className="w-4 h-4 text-[#6d4aff]" />
            <span>Patient Queue ({queue.length})</span>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading queue...</div>
          ) : queue.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No patients in consultation queue.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Visit #</th>
                    <th className="py-2.5 px-4">Patient</th>
                    <th className="py-2.5 px-4">Task Status</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {queue.map((row) => (
                    <tr key={row.task_id}>
                      <td className="py-2.5 px-4 font-mono text-[11px]">{row.visit_number}</td>
                      <td className="py-2.5 px-4 font-semibold">{row.patient_name}</td>
                      <td className="py-2.5 px-4"><Badge variant={row.status === 'completed' ? 'active' : 'inactive'}>{row.status}</Badge></td>
                      <td className="py-2.5 px-4 text-right space-x-2">
                        {!row.consultation_id && (
                          <Button size="sm" variant="primary" icon={<Play className="w-3 h-3" />} onClick={() => void handleStartConsultation(row)}>
                            Start
                          </Button>
                        )}
                        {row.consultation_id && row.status !== 'completed' && (
                          <>
                            <Button size="sm" variant="outline" onClick={() => void loadConsultationDetail(row.consultation_id!)}>
                              Open Chart
                            </Button>
                            <Button size="sm" variant="secondary" icon={<CheckCircle2 className="w-3 h-3" />} onClick={() => void handleCompleteConsultation(row.consultation_id!)}>
                              Complete
                            </Button>
                          </>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {activeConsultation && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-5 space-y-5 shadow-sm">
            <div className="flex items-center justify-between border-b border-[#eae8f1] pb-3">
              <div>
                <h3 className="text-[14px] font-bold text-[#202033]">
                  Active Consultation: {activeConsultation.patient_name}
                </h3>
                <p className="text-[11px] text-[#77778b]">
                  Consultation ID: <span className="font-mono">{activeConsultation.id}</span>
                </p>
              </div>
              <Button variant="secondary" icon={<CheckCircle2 className="w-3.5 h-3.5" />} onClick={() => void handleCompleteConsultation(activeConsultation.id)}>
                Complete &amp; Route Visit
              </Button>
            </div>

            {/* Clinical Notes & Follow-up */}
            <form onSubmit={handleSaveNotes} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
              <input value={complaints} onChange={(e) => setComplaints(e.target.value)} placeholder="Complaints" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input value={examNotes} onChange={(e) => setExamNotes(e.target.value)} placeholder="Examination notes" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input value={advice} onChange={(e) => setAdvice(e.target.value)} placeholder="Clinical advice" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <div className="flex gap-2">
                <input type="date" value={followUpDate} onChange={(e) => setFollowUpDate(e.target.value)} title="Follow-up date" className="flex-1 h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                <Button type="submit" variant="outline">Save Notes</Button>
              </div>
            </form>

            {/* Diagnosis */}
            <form onSubmit={handleAddDiagnosis} className="space-y-2 border-t border-[#eae8f1] pt-4">
              <h4 className="text-[12px] font-bold text-[#202033]">Diagnoses ({activeConsultation.diagnoses.length})</h4>
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                <input required value={diagnosisName} onChange={(e) => setDiagnosisName(e.target.value)} placeholder="Diagnosis name" className="h-[36px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                <input value={icdCode} onChange={(e) => setIcdCode(e.target.value)} placeholder="ICD code (optional)" className="h-[36px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                <select value={diagnosisType} onChange={(e) => setDiagnosisType(e.target.value as 'primary' | 'secondary' | 'provisional')} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                  <option value="primary">Primary</option>
                  <option value="secondary">Secondary</option>
                  <option value="provisional">Provisional</option>
                </select>
                <Button type="submit" size="sm" icon={<Plus className="w-3.5 h-3.5" />}>Add Diagnosis</Button>
              </div>
              {activeConsultation.diagnoses.length > 0 && (
                <ul className="text-[11px] text-[#55556b] list-disc pl-5">
                  {activeConsultation.diagnoses.map((d) => (
                    <li key={d.id}>{d.diagnosis_name} ({d.diagnosis_type}{d.icd_code ? ` · ${d.icd_code}` : ''})</li>
                  ))}
                </ul>
              )}
            </form>

            {/* Prescription Items */}
            <form onSubmit={handleAddPrescriptionItem} className="space-y-2 border-t border-[#eae8f1] pt-4">
              <h4 className="text-[12px] font-bold text-[#202033] flex items-center gap-1.5">
                <Pill className="w-3.5 h-3.5 text-[#6d4aff]" /> Prescription Medicines
              </h4>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <select aria-label="Medicine source" value={medicineEntryMode} onChange={(e) => {
                  setMedicineEntryMode(e.target.value as 'catalog' | 'manual');
                  setSelectedMedicineId('');
                  setManualMedicineName('');
                  setManualMedicineDetails('');
                }} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                  <option value="catalog">Catalog medicine</option>
                  <option value="manual">Manual medicine</option>
                </select>
                {medicineEntryMode === 'catalog' ? (
                  <select required value={selectedMedicineId} onChange={(e) => setSelectedMedicineId(e.target.value)} className="sm:col-span-2 h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                    <option value="">Select hospital catalog medicine...</option>
                    {medicines.map((m) => (
                      <option key={m.id} value={m.id}>{m.name} {m.strength} (Stock: {m.total_stock})</option>
                    ))}
                  </select>
                ) : (
                  <>
                    <input required value={manualMedicineName} onChange={(e) => setManualMedicineName(e.target.value)} placeholder="Medicine name" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                    <input value={manualMedicineDetails} onChange={(e) => setManualMedicineDetails(e.target.value)} placeholder="Optional medicine details" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                  </>
                )}
                <input required value={dosage} onChange={(e) => setDosage(e.target.value)} placeholder="Dosage" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                <input required value={frequency} onChange={(e) => setFrequency(e.target.value)} placeholder="Frequency (1-0-1)" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                <input required type="number" min={1} value={durationDays} onChange={(e) => setDurationDays(Number(e.target.value))} placeholder="Days" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                <input required type="number" min={1} value={medQuantity} onChange={(e) => setMedQuantity(Number(e.target.value))} placeholder="Quantity" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                <input value={medInstructions} onChange={(e) => setMedInstructions(e.target.value)} placeholder="Instructions" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px] sm:col-span-2" />
                <Button type="submit" size="sm">Add prescription item</Button>
              </div>
              {activeConsultation.prescriptions.flatMap((p) => p.items).length > 0 && (
                <ul className="text-[11px] text-[#55556b] list-disc pl-5">
                  {activeConsultation.prescriptions.flatMap((p) => p.items).map((item) => (
                    <li key={item.id}>
                      {item.medicine_name || item.manual_medicine_name || 'Medicine'}
                      {item.manual_medicine_name && <span className="text-[#77778b]"> (Manual)</span>}
                      {' — '}{item.dosage}, {item.frequency} for {item.duration_days}d (Qty: {item.quantity})
                      {item.manual_medicine_details && <span className="text-[#77778b]"> · {item.manual_medicine_details}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </form>

            {/* Diagnostic Test Order */}
            <form onSubmit={handleOrderDiagnosticTest} className="space-y-2 border-t border-[#eae8f1] pt-4">
              <h4 className="text-[12px] font-bold text-[#202033] flex items-center gap-1.5">
                <FlaskConical className="w-3.5 h-3.5 text-[#6d4aff]" /> Order Diagnostic Test (Optional)
              </h4>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <select aria-label="Diagnostic test source" value={diagnosticEntryMode} onChange={(e) => {
                  setDiagnosticEntryMode(e.target.value as 'catalog' | 'manual');
                  setSelectedTestId('');
                  setManualTestName('');
                  setManualTestDetails('');
                }} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                  <option value="catalog">Catalog test</option>
                  <option value="manual">Manual test</option>
                </select>
                {diagnosticEntryMode === 'catalog' ? (
                  <select value={selectedTestId} onChange={(e) => setSelectedTestId(e.target.value)} className="sm:col-span-2 h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                    <option value="">Select hospital catalog test...</option>
                    {diagTests.map((t) => (
                      <option key={t.id} value={t.id}>{t.name} {t.test_code ? `(${t.test_code})` : ''}{t.price == null ? '' : ` — ${t.price}`}</option>
                    ))}
                  </select>
                ) : (
                  <>
                    <input value={manualTestName} onChange={(e) => setManualTestName(e.target.value)} placeholder="Manual test name" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                    <input value={manualTestDetails} onChange={(e) => setManualTestDetails(e.target.value)} placeholder="Optional test details" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
                  </>
                )}
                <Button type="button" size="sm" variant="outline" onClick={handleAddDiagnosticItem}>Add Test</Button>
                <Button type="submit" size="sm" disabled={!pendingDiagnosticItems.length}>Create Order ({pendingDiagnosticItems.length})</Button>
              </div>
              {pendingDiagnosticItems.length > 0 && (
                <ul className="text-[11px] text-[#55556b] list-disc pl-5">
                  {pendingDiagnosticItems.map((item, index) => (
                    <li key={`${item.label}-${index}`} className="flex items-center gap-2">
                      <span>{item.label}</span>
                      <button type="button" className="text-[#d95766]" onClick={() => setPendingDiagnosticItems((current) => current.filter((_, itemIndex) => itemIndex !== index))}>Remove</button>
                    </li>
                  ))}
                </ul>
              )}
            </form>
          </div>
        )}

        {/* Diagnostic Report Verification */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center justify-between">
            <div className="flex items-center gap-2 font-bold text-[13px]">
              <FileText className="w-4 h-4 text-[#6d4aff]" />
              <span>Diagnostic Report Verification ({diagReports.filter((r) => r.status === 'ready_for_verification').length} pending)</span>
            </div>
            <Button size="sm" variant="outline" icon={<RefreshCw className="w-3 h-3" />} onClick={() => void loadQueue()}>
              Refresh
            </Button>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading diagnostic reports...</div>
          ) : diagReports.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No diagnostic reports found for this hospital.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Report #</th>
                    <th className="py-2.5 px-4">Patient &amp; Visit</th>
                    <th className="py-2.5 px-4">Summary</th>
                    <th className="py-2.5 px-4">Verification</th>
                    <th className="py-2.5 px-4">Release</th>
                    <th className="py-2.5 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {diagReports.map((report) => {
                    const order = diagOrders.find((o) => o.id === report.test_order);
                    const isBusy = verifyingReportId === report.id;
                    return (
                      <tr key={report.id}>
                        <td className="py-2.5 px-4">
                          <div className="font-mono font-semibold">{report.report_number}</div>
                          {report.file_url && (
                            <a
                              href={report.file_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-[11px] text-[#6d4aff] hover:underline"
                            >
                              Report File
                            </a>
                          )}
                        </td>
                        <td className="py-2.5 px-4">
                          <div className="font-medium text-[#202033]">{order?.patient_name || order?.patient || 'Patient'}</div>
                          <div className="text-[11px] text-[#77778b]">{order?.visit_number ? `Visit ${order.visit_number}` : 'Standalone'}</div>
                        </td>
                        <td className="py-2.5 px-4 max-w-xs">{report.summary || '—'}</td>
                        <td className="py-2.5 px-4">
                          <Badge
                            variant={
                              report.status === 'verified'
                                ? 'active'
                                : report.status === 'ready_for_verification'
                                  ? 'pending'
                                  : report.status === 'rejected'
                                    ? 'suspended'
                                    : 'neutral'
                            }
                          >
                            {report.status}
                          </Badge>
                          {report.rejection_reason && (
                            <div className="text-[11px] text-[#d95766] mt-1">
                              Rejected: {report.rejection_reason}
                            </div>
                          )}
                          {report.rejected_at && (
                            <div className="text-[10px] text-[#77778b] mt-0.5">
                              {new Date(report.rejected_at).toLocaleString()}
                            </div>
                          )}
                        </td>
                        <td className="py-2.5 px-4">
                          {report.released_at ? (
                            <Badge variant="active">Released</Badge>
                          ) : report.status === 'verified' ? (
                            <Badge variant="pending">Awaiting Invoice Settlement</Badge>
                          ) : (
                            <Badge variant="neutral">Not Released</Badge>
                          )}
                        </td>
                        <td className="py-2.5 px-4 text-right">
                          {report.status === 'ready_for_verification' && (
                            <div className="inline-flex items-center gap-1.5">
                              <Button
                                size="sm"
                                variant="secondary"
                                icon={<ShieldCheck className="w-3 h-3" />}
                                disabled={isBusy || rejectingReport}
                                onClick={() => void handleVerifyDiagnosticReport(report.id)}
                              >
                                {isBusy ? 'Verifying...' : 'Verify Report'}
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={isBusy || rejectingReport}
                                onClick={() => {
                                  setRejectReportTarget(report);
                                  setRejectReportReason('');
                                }}
                              >
                                Reject
                              </Button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {rejectReportTarget && (
          <form onSubmit={handleRejectDiagnosticReport} className="bg-white border border-[#f8d7da] rounded-[12px] p-4 space-y-3">
            <h3 className="text-[13px] font-bold text-[#d95766]">
              Reject Diagnostic Report {rejectReportTarget.report_number}
            </h3>
            <input
              required
              value={rejectReportReason}
              onChange={(e) => setRejectReportReason(e.target.value)}
              placeholder="Rejection reason *"
              className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
            />
            <div className="flex gap-2">
              <Button type="submit" size="sm" variant="secondary" disabled={rejectingReport || !rejectReportReason.trim()}>
                {rejectingReport ? 'Rejecting...' : 'Confirm Reject Report'}
              </Button>
              <Button type="button" size="sm" variant="outline" onClick={() => setRejectReportTarget(null)}>Close</Button>
            </div>
          </form>
        )}
      </div>
    </DashboardLayout>
  );
};
