import React, { useCallback, useEffect, useState } from 'react';
import { CalendarPlus, CheckCircle, RefreshCw } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';
import { doctorDropdownPlaceholder, toActiveDoctorOptions } from '../../services/doctorProfileFlow.js';

interface AppointmentItem {
  id: string;
  patient: string;
  patient_name: string;
  doctor: string;
  doctor_name: string;
  appointment_date: string;
  appointment_time: string;
  status: string;
  patient_visit: string | null;
}

interface PatientVisitItem {
  id: string;
  visit_number: string;
  patient: string;
  visit_type: string;
  status: string;
  visit_date: string;
}

interface SimpleOption {
  id: string;
  label: string;
}

export const ClinicPortalPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [visits, setVisits] = useState<PatientVisitItem[]>([]);
  const [patients, setPatients] = useState<SimpleOption[]>([]);
  const [doctors, setDoctors] = useState<SimpleOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [selectedPatient, setSelectedPatient] = useState('');
  const [selectedDoctor, setSelectedDoctor] = useState('');
  const [apptDate, setApptDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [apptTime, setApptTime] = useState('10:00');
  const [bookingSource, setBookingSource] = useState<'reception' | 'follow_up'>('reception');
  const [walkInPatient, setWalkInPatient] = useState('');
  const [walkInComplaint, setWalkInComplaint] = useState('Walk-in OPD consultation');
  const [submitting, setSubmitting] = useState(false);

  const loadClinicData = useCallback(async () => {
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [apptRes, visitRes, patRes, docRes] = await Promise.all([
        apiFetch<AppointmentItem[] | { results: AppointmentItem[] }>('/api/clinic/appointments/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<PatientVisitItem[] | { results: PatientVisitItem[] }>('/api/patient-visits/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<Array<{ id: string; first_name: string; last_name: string; patient_number: string }> | { results: Array<{ id: string; first_name: string; last_name: string; patient_number: string }> }>('/api/patients/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<Array<{ id: string; first_name: string; last_name: string; doctor_code: string; status: string }> | { results: Array<{ id: string; first_name: string; last_name: string; doctor_code: string; status: string }> }>('/api/doctors/', { method: 'GET' }, { hospitalId: activeHospitalId }),
      ]);
      setAppointments(unwrapList(apptRes));
      setVisits(unwrapList(visitRes));
      setPatients(unwrapList(patRes).map((p) => ({ id: p.id, label: `${p.first_name} ${p.last_name} (${p.patient_number})` })));
      const activeDoctorOptions = toActiveDoctorOptions(unwrapList(docRes));
      setDoctors(activeDoctorOptions);
      setSelectedDoctor((selected) =>
        activeDoctorOptions.some((doctor) => doctor.id === selected) ? selected : ''
      );
    } catch (err) {
      setDoctors([]);
      setSelectedDoctor('');
      setError(err instanceof Error ? err.message : 'Failed to load clinic appointments.');
    } finally {
      setLoading(false);
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void loadClinicData();
  }, [loadClinicData]);

  const handleBookAppointment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !selectedPatient || !selectedDoctor) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        '/api/clinic/appointments/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: activeHospitalId,
            patient: selectedPatient,
            doctor: selectedDoctor,
            appointment_date: apptDate,
            appointment_time: `${apptTime}:00`,
            booking_source: bookingSource,
            status: 'confirmed',
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(
        bookingSource === 'follow_up'
          ? 'Follow-up appointment booked (creates a new visit upon check-in).'
          : 'Appointment booked and confirmed.'
      );
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to book appointment.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleWalkInCheckIn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !walkInPatient) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const visit = await apiFetch<{ visit_number: string }>(
        '/api/patient-visits/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: activeHospitalId,
            patient: walkInPatient,
            visit_type: 'opd',
            chief_complaint: walkInComplaint,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Walk-in PatientVisit ${visit.visit_number} created and queued.`);
      setWalkInPatient('');
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create walk-in visit.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCheckIn = async (appointmentId: string) => {
    setError(null);
    setSuccess(null);
    try {
      const res = await apiFetch<{ patient_visit: { visit_number: string } }>(
        `/api/clinic/appointments/${appointmentId}/check-in/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Checked in. PatientVisit ${res.patient_visit.visit_number} created.`);
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to check in appointment.');
    }
  };

  const handleCheckout = async (visitId: string, visitNumber: string) => {
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/patient-visits/${visitId}/checkout/`,
        { method: 'POST' },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Visit ${visitNumber} checked out and completed.`);
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to checkout visit.');
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Clinic & Reception Check-in"
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Appointments &amp; Check-in</h2>
            <p className="text-[11px] text-[#77778b]">Book appointments, check in patients, and track PatientVisits.</p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadClinicData()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        {/* Book Appointment Form */}
        <form onSubmit={handleBookAppointment} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 grid grid-cols-1 sm:grid-cols-6 gap-3 items-end">
          <div>
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Patient</label>
            <select required value={selectedPatient} onChange={(e) => setSelectedPatient(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">Select Patient...</option>
              {patients.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Doctor</label>
            <select required value={selectedDoctor} onChange={(e) => setSelectedDoctor(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">
                {doctorDropdownPlaceholder({ loading, error: Boolean(error), doctors })}
              </option>
              {doctors.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Visit Source</label>
            <select value={bookingSource} onChange={(e) => setBookingSource(e.target.value as 'reception' | 'follow_up')} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="reception">New / Reception</option>
              <option value="follow_up">Follow-up</option>
            </select>
          </div>
          <div>
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Date</label>
            <input type="date" required value={apptDate} onChange={(e) => setApptDate(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          </div>
          <div>
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Time</label>
            <input type="time" required value={apptTime} onChange={(e) => setApptTime(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          </div>
          <Button type="submit" disabled={submitting} icon={<CalendarPlus className="w-3.5 h-3.5" />}>
            {submitting ? 'Booking...' : 'Book Appointment'}
          </Button>
        </form>

        {/* Walk-in Direct Visit Check-in */}
        <form onSubmit={handleWalkInCheckIn} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div>
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Walk-in Patient</label>
            <select required value={walkInPatient} onChange={(e) => setWalkInPatient(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">Select Patient...</option>
              {patients.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </div>
          <div className="sm:col-span-2">
            <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Chief Complaint</label>
            <input value={walkInComplaint} onChange={(e) => setWalkInComplaint(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
          </div>
          <Button type="submit" variant="secondary" disabled={submitting}>
            Walk-in Check-in
          </Button>
        </form>

        {/* Appointments Table */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] font-bold text-[13px] text-[#202033]">
            Appointments ({appointments.length})
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading appointments...</div>
          ) : appointments.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No appointments found.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Patient</th>
                    <th className="py-2.5 px-4">Doctor</th>
                    <th className="py-2.5 px-4">Date &amp; Time</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {appointments.map((a) => (
                    <tr key={a.id}>
                      <td className="py-2.5 px-4 font-semibold text-[#202033]">{a.patient_name || a.patient}</td>
                      <td className="py-2.5 px-4">{a.doctor_name || a.doctor}</td>
                      <td className="py-2.5 px-4">{a.appointment_date} {a.appointment_time}</td>
                      <td className="py-2.5 px-4"><Badge variant={a.status === 'completed' ? 'active' : 'neutral'}>{a.status}</Badge></td>
                      <td className="py-2.5 px-4 text-right">
                        {a.status === 'confirmed' && !a.patient_visit && (
                          <Button size="sm" variant="secondary" icon={<CheckCircle className="w-3 h-3" />} onClick={() => void handleCheckIn(a.id)}>
                            Check-in
                          </Button>
                        )}
                        {a.patient_visit && <span className="text-[10px] font-mono text-[#77778b]">Visit Linked</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Active PatientVisits */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] font-bold text-[13px] text-[#202033]">
            Patient Visits ({visits.length})
          </div>
          {visits.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No visits recorded yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Visit #</th>
                    <th className="py-2.5 px-4">Visit UUID</th>
                    <th className="py-2.5 px-4">Type</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {visits.map((v) => (
                    <tr key={v.id}>
                      <td className="py-2.5 px-4 font-semibold">{v.visit_number}</td>
                      <td className="py-2.5 px-4 font-mono text-[10px] text-[#77778b]">{v.id}</td>
                      <td className="py-2.5 px-4 uppercase text-[11px]">{v.visit_type}</td>
                      <td className="py-2.5 px-4"><Badge variant={v.status === 'completed' ? 'active' : 'inactive'}>{v.status}</Badge></td>
                      <td className="py-2.5 px-4 text-right">
                        {v.status !== 'completed' && v.status !== 'cancelled' && (
                          <Button
                            size="sm"
                            variant="primary"
                            icon={<CheckCircle className="w-3 h-3" />}
                            onClick={() => void handleCheckout(v.id, v.visit_number)}
                          >
                            Checkout
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </DashboardLayout>
  );
};
