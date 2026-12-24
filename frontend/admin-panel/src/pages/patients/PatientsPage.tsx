import React, { useCallback, useEffect, useRef, useState } from 'react';
import { FileText, Plus, RefreshCw, Search, X } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';

interface PatientRecord {
  id: string;
  hospital: string;
  patient_number: string;
  first_name: string;
  last_name: string;
  full_name?: string;
  gender: string;
  date_of_birth: string | null;
  phone: string;
  email?: string;
  status: string;
}

interface PatientHistoryResponse {
  patient: PatientRecord;
  visits: Array<{
    id: string;
    visit_number: string;
    visit_type: string;
    visit_date: string;
    status: string;
    consultations: Array<{
      id: string;
      doctor_name: string;
      status: string;
      complaints: string;
      diagnoses: Array<{ id: string; diagnosis_name: string; diagnosis_type: string }>;
      prescriptions: Array<{
        id: string;
        items: Array<{ id: string; dosage: string; frequency: string; quantity: number }>;
      }>;
    }>;
    diagnostic_orders: Array<{
      id: string;
      status: string;
      diagnostic_report: { report_number: string; status: string; summary: string } | null;
    }>;
  }>;
  standalone_diagnostic_orders: Array<{ id: string; status: string }>;
}

export const PatientsPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [patients, setPatients] = useState<PatientRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [patientNumber, setPatientNumber] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [gender, setGender] = useState('male');
  const [dob, setDob] = useState('1995-01-01');
  const [phone, setPhone] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const [history, setHistory] = useState<PatientHistoryResponse | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const loadSeqRef = useRef(0);
  const historySeqRef = useRef(0);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    loadSeqRef.current += 1;
    historySeqRef.current += 1;
    setPatients([]);
    setSearchQuery('');
    setShowForm(false);
    setPatientNumber('');
    setFirstName('');
    setLastName('');
    setPhone('');
    setHistory(null);
    setHistoryLoading(false);
    setError(null);
    setSuccess(null);
  }, [activeHospitalId]);

  const loadPatients = useCallback(async (searchOverride?: string) => {
    const reqSeq = ++loadSeqRef.current;
    const reqHospitalId = activeHospitalId;
    if (!reqHospitalId) {
      setPatients([]);
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    const q = (searchOverride ?? searchQuery).trim();
    const qs = q ? `?search=${encodeURIComponent(q)}` : '';
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<PatientRecord[] | { results: PatientRecord[] }>(
        `/api/patients/${qs}`,
        { method: 'GET' },
        { hospitalId: reqHospitalId }
      );
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setPatients(unwrapList(data));
    } catch (err) {
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to load patients.');
    } finally {
      if (reqSeq === loadSeqRef.current && activeHospitalIdRef.current === reqHospitalId) {
        setLoading(false);
      }
    }
  }, [activeHospitalId, searchQuery]);

  useEffect(() => {
    void loadPatients();
  }, [loadPatients]);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const payload: Record<string, unknown> = {
        hospital: activeHospitalId,
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        gender,
        date_of_birth: dob || null,
        phone: phone.trim(),
      };
      if (patientNumber.trim()) {
        payload.patient_number = patientNumber.trim();
      }
      const created = await apiFetch<PatientRecord>(
        '/api/patients/',
        {
          method: 'POST',
          body: JSON.stringify(payload),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Patient ${created.patient_number} registered successfully.`);
      setPatientNumber('');
      setFirstName('');
      setLastName('');
      setPhone('');
      setShowForm(false);
      await loadPatients();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to register patient.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleViewHistory = async (patientId: string) => {
    const reqHospitalId = activeHospitalId;
    if (!reqHospitalId) return;
    const reqSeq = ++historySeqRef.current;
    setHistoryLoading(true);
    setError(null);
    try {
      const res = await apiFetch<PatientHistoryResponse>(
        `/api/patients/${patientId}/history/`,
        { method: 'GET' },
        { hospitalId: reqHospitalId }
      );
      if (reqSeq !== historySeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setHistory(res);
    } catch (err) {
      if (reqSeq !== historySeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to load patient history.');
    } finally {
      if (reqSeq === historySeqRef.current && activeHospitalIdRef.current === reqHospitalId) {
        setHistoryLoading(false);
      }
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Patient Management"
    >
      <div className="flex flex-col gap-4 max-w-[1440px] mx-auto">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Patient Registry &amp; History</h2>
            <p className="text-[11px] text-[#77778b]">Register patients once and inspect longitudinal visit history.</p>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadPatients()}>
              Refresh
            </Button>
            <Button
              variant="primary"
              icon={showForm ? <X className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
              onClick={() => setShowForm((p) => !p)}
              disabled={!activeHospitalId}
            >
              {showForm ? 'Close' : 'Register Patient'}
            </Button>
          </div>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        {showForm && (
          <form onSubmit={handleRegister} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 grid grid-cols-1 sm:grid-cols-3 gap-3">
            <input value={patientNumber} onChange={(e) => setPatientNumber(e.target.value)} placeholder="Patient Number (optional — auto-generated)" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input required value={firstName} onChange={(e) => setFirstName(e.target.value)} placeholder="First Name" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input required value={lastName} onChange={(e) => setLastName(e.target.value)} placeholder="Last Name" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <select value={gender} onChange={(e) => setGender(e.target.value)} className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </select>
            <input type="date" value={dob} onChange={(e) => setDob(e.target.value)} className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input required value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone (+8801...)" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <div className="sm:col-span-3 flex justify-end">
              <Button type="submit" disabled={submitting}>{submitting ? 'Saving...' : 'Save Patient'}</Button>
            </div>
          </form>
        )}

        <div className="bg-white border border-[#eae8f1] rounded-[12px] p-3 flex flex-col sm:flex-row gap-2 items-stretch sm:items-center">
          <div className="relative flex-1">
            <Search className="w-3.5 h-3.5 text-[#77778b] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search patients by name, patient #, phone, or email..."
              className="w-full h-[36px] pl-9 pr-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
            />
          </div>
          {searchQuery && (
            <Button variant="ghost" size="sm" onClick={() => setSearchQuery('')}>
              Clear
            </Button>
          )}
        </div>

        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          {loading ? (
            <div className="p-8 text-center text-[12px] text-[#77778b]">Loading patients...</div>
          ) : patients.length === 0 ? (
            <div className="p-8 text-center text-[12px] text-[#77778b]">No patients registered in this hospital yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-3 px-4">Patient</th>
                    <th className="py-3 px-4">Patient #</th>
                    <th className="py-3 px-4">Gender</th>
                    <th className="py-3 px-4">Phone</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4 text-right">History</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {patients.map((p) => (
                    <tr key={p.id} className="hover:bg-[#faf9fd]">
                      <td className="py-3 px-4 font-semibold text-[#202033]">
                        {p.full_name || `${p.first_name} ${p.last_name}`}
                      </td>
                      <td className="py-3 px-4 font-mono text-[11px]">{p.patient_number}</td>
                      <td className="py-3 px-4 capitalize">{p.gender}</td>
                      <td className="py-3 px-4">{p.phone}</td>
                      <td className="py-3 px-4"><Badge variant={p.status === 'active' ? 'active' : 'neutral'}>{p.status}</Badge></td>
                      <td className="py-3 px-4 text-right">
                        <Button size="sm" variant="secondary" icon={<FileText className="w-3 h-3" />} onClick={() => void handleViewHistory(p.id)}>
                          View History
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {(historyLoading || history) && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-5 shadow-sm">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-[14px] font-bold text-[#202033]">
                {historyLoading ? 'Loading Patient History...' : `Clinical History: ${history?.patient.first_name} ${history?.patient.last_name}`}
              </h3>
              {history && <Button size="sm" variant="ghost" onClick={() => setHistory(null)}>Close</Button>}
            </div>
            {history && (
              <div className="space-y-3 text-[12px]">
                {history.visits.length === 0 ? (
                  <p className="text-[#77778b]">No visits recorded for this patient.</p>
                ) : (
                  history.visits.map((v) => (
                    <div key={v.id} className="p-3 rounded-[8px] border border-[#eae8f1] bg-[#faf9fd]">
                      <div className="flex justify-between font-semibold text-[#202033] mb-1">
                        <span>Visit {v.visit_number} ({v.visit_type})</span>
                        <span>Status: {v.status}</span>
                      </div>
                      <p className="text-[11px] text-[#77778b]">
                        Consultations: {v.consultations.length} · Diagnostic Orders: {v.diagnostic_orders.length}
                      </p>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
};
