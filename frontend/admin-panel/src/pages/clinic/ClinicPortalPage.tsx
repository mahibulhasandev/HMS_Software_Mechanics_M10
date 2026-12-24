import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CalendarPlus,
  CheckCircle,
  Clock,
  Pencil,
  RefreshCw,
  Search,
  UserPlus,
  XCircle,
} from 'lucide-react';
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
  booking_source: string;
  reason: string;
  cancellation_reason: string;
  patient_visit: string | null;
}

interface PatientVisitItem {
  id: string;
  visit_number: string;
  patient: string;
  visit_type: string;
  status: string;
  visit_date: string;
  cancellation_reason?: string;
  cancelled_at?: string | null;
}

interface AvailableSlot {
  time: string;
  display_time: string;
  slot_minutes: number;
  available_capacity: number;
}

interface SimpleOption {
  id: string;
  label: string;
}

function getLocalDateString(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export const ClinicPortalPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId, activeEmployment, isPlatformSuperAdmin } = useAuth();
  const canManageFrontDesk =
    isPlatformSuperAdmin ||
    activeEmployment?.role === 'receptionist' ||
    activeEmployment?.role === 'hospital_admin';
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [visits, setVisits] = useState<PatientVisitItem[]>([]);
  const [patients, setPatients] = useState<SimpleOption[]>([]);
  const [doctors, setDoctors] = useState<SimpleOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [doctorsLoadError, setDoctorsLoadError] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Patient search & quick registration
  const [patientSearch, setPatientSearch] = useState('');
  const [showQuickRegister, setShowQuickRegister] = useState(false);
  const [regPatientNumber, setRegPatientNumber] = useState('');
  const [regFirstName, setRegFirstName] = useState('');
  const [regLastName, setRegLastName] = useState('');
  const [regGender, setRegGender] = useState<'male' | 'female' | 'other'>('male');
  const [regPhone, setRegPhone] = useState('');

  // Booking state
  const [selectedPatient, setSelectedPatient] = useState('');
  const [selectedDoctor, setSelectedDoctor] = useState('');
  const [apptDate, setApptDate] = useState(() => getLocalDateString());
  const [apptTime, setApptTime] = useState('');
  const [bookingSource, setBookingSource] = useState<'reception' | 'follow_up'>('reception');
  const [bookingReason, setBookingReason] = useState('');
  const [slots, setSlots] = useState<AvailableSlot[]>([]);
  const [slotsLoading, setSlotsLoading] = useState(false);

  // Walk-in state
  const [walkInPatient, setWalkInPatient] = useState('');
  const [walkInComplaint, setWalkInComplaint] = useState('Walk-in OPD consultation');
  const [submitting, setSubmitting] = useState(false);
  const [submittingActionId, setSubmittingActionId] = useState<string | null>(null);

  // Appointment search & filters
  const [apptSearch, setApptSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [doctorFilter, setDoctorFilter] = useState('all');
  const [dateFilter, setDateFilter] = useState('');

  // Reschedule & Cancel modal/inline state
  const [rescheduleAppt, setRescheduleAppt] = useState<AppointmentItem | null>(null);
  const [reschedDate, setReschedDate] = useState('');
  const [reschedTime, setReschedTime] = useState('');
  const [cancelAppt, setCancelAppt] = useState<AppointmentItem | null>(null);
  const [cancelReason, setCancelReason] = useState('');
  const [cancelVisit, setCancelVisit] = useState<PatientVisitItem | null>(null);
  const [cancelVisitReason, setCancelVisitReason] = useState('');

  const loadSeqRef = useRef(0);
  const activeHospitalIdRef = useRef(activeHospitalId);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
  }, [activeHospitalId]);

  useEffect(() => {
    loadSeqRef.current += 1;
    setAppointments([]);
    setVisits([]);
    setPatients([]);
    setDoctors([]);
    setPatientSearch('');
    setShowQuickRegister(false);
    setRegPatientNumber('');
    setRegFirstName('');
    setRegLastName('');
    setRegGender('male');
    setRegPhone('');
    setDoctorsLoadError(false);
    setSelectedPatient('');
    setSelectedDoctor('');
    setApptDate(getLocalDateString());
    setApptTime('');
    setBookingSource('reception');
    setBookingReason('');
    setSlots([]);
    setSlotsLoading(false);
    setWalkInPatient('');
    setWalkInComplaint('Walk-in OPD consultation');
    setApptSearch('');
    setStatusFilter('all');
    setDoctorFilter('all');
    setDateFilter('');
    setRescheduleAppt(null);
    setReschedDate('');
    setReschedTime('');
    setCancelAppt(null);
    setCancelReason('');
    setCancelVisit(null);
    setCancelVisitReason('');
    setError(null);
    setSuccess(null);
  }, [activeHospitalId]);

  const loadClinicData = useCallback(async () => {
    const seq = ++loadSeqRef.current;
    if (!activeHospitalId) {
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }
    setLoading(true);
    setDoctorsLoadError(false);
    setError(null);
    try {
      const [apptRes, visitRes, patRes, docRes] = await Promise.all([
        apiFetch<AppointmentItem[] | { results: AppointmentItem[] }>('/api/clinic/appointments/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<PatientVisitItem[] | { results: PatientVisitItem[] }>('/api/patient-visits/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<Array<{ id: string; first_name: string; last_name: string; patient_number: string; phone?: string }> | { results: Array<{ id: string; first_name: string; last_name: string; patient_number: string; phone?: string }> }>('/api/patients/', { method: 'GET' }, { hospitalId: activeHospitalId }),
        apiFetch<Array<{ id: string; first_name: string; last_name: string; doctor_code: string; status: string }> | { results: Array<{ id: string; first_name: string; last_name: string; doctor_code: string; status: string }> }>('/api/doctors/', { method: 'GET' }, { hospitalId: activeHospitalId }),
      ]);
      if (seq !== loadSeqRef.current) return;
      setAppointments(unwrapList(apptRes));
      setVisits(unwrapList(visitRes));
      const patientOptions = unwrapList(patRes).map((p) => ({
        id: p.id,
        label: `${p.first_name} ${p.last_name} (${p.patient_number}${p.phone ? ` · ${p.phone}` : ''})`,
      }));
      setPatients(patientOptions);
      setSelectedPatient((selected) =>
        patientOptions.some((p) => p.id === selected) ? selected : ''
      );
      setWalkInPatient((selected) =>
        patientOptions.some((p) => p.id === selected) ? selected : ''
      );
      const activeDoctorOptions = toActiveDoctorOptions(unwrapList(docRes));
      setDoctors(activeDoctorOptions);
      setSelectedDoctor((selected) =>
        activeDoctorOptions.some((doctor) => doctor.id === selected) ? selected : ''
      );
      setDoctorFilter((selected) =>
        selected === 'all' || activeDoctorOptions.some((doctor) => doctor.id === selected) ? selected : 'all'
      );
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setDoctors([]);
      setSelectedDoctor('');
      setDoctorsLoadError(true);
      setError(err instanceof Error ? err.message : 'Failed to load clinic appointments.');
    } finally {
      if (seq === loadSeqRef.current) setLoading(false);
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void loadClinicData();
  }, [loadClinicData]);

  // Fetch backend available slots whenever doctor + date changes
  useEffect(() => {
    if (!activeHospitalId || !selectedDoctor || !apptDate) {
      setSlots([]);
      setApptTime('');
      return;
    }

    let cancelled = false;
    setSlotsLoading(true);
    apiFetch<{ available_slots: AvailableSlot[] }>(
      `/api/clinic/doctors/${selectedDoctor}/available-slots/?date=${encodeURIComponent(apptDate)}`,
      { method: 'GET' },
      { hospitalId: activeHospitalId }
    )
      .then((res) => {
        if (cancelled) return;
        const nextSlots = res.available_slots || [];
        setSlots(nextSlots);
        setApptTime(nextSlots.length > 0 ? nextSlots[0].time : '');
      })
      .catch((err) => {
        if (!cancelled) {
          setSlots([]);
          setApptTime('');
          setError(err instanceof Error ? err.message : 'Failed to load available slots.');
        }
      })
      .finally(() => {
        if (!cancelled) setSlotsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeHospitalId, selectedDoctor, apptDate]);

  const filteredPatients = useMemo(() => {
    const q = patientSearch.trim().toLowerCase();
    if (!q) return patients;
    return patients.filter((p) => p.label.toLowerCase().includes(q));
  }, [patients, patientSearch]);

  const filteredAppointments = useMemo(() => {
    const q = apptSearch.trim().toLowerCase();
    return appointments.filter((a) => {
      if (statusFilter !== 'all' && a.status !== statusFilter) return false;
      if (doctorFilter !== 'all' && a.doctor !== doctorFilter) return false;
      if (dateFilter && a.appointment_date !== dateFilter) return false;
      if (!q) return true;
      return (
        (a.patient_name || '').toLowerCase().includes(q) ||
        (a.doctor_name || '').toLowerCase().includes(q) ||
        a.id.toLowerCase().includes(q)
      );
    });
  }, [appointments, apptSearch, statusFilter, doctorFilter, dateFilter]);

  const handleQuickRegisterPatient = async (e: React.FormEvent) => {
    e.preventDefault();
    const requestHospitalId = activeHospitalId;
    if (!requestHospitalId || submitting) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const patientPayload: Record<string, string> = {
        hospital: requestHospitalId,
        first_name: regFirstName.trim(),
        last_name: regLastName.trim(),
        gender: regGender,
        phone: regPhone.trim(),
      };
      if (regPatientNumber.trim()) {
        patientPayload.patient_number = regPatientNumber.trim();
      }
      const created = await apiFetch<{ id: string; patient_number: string }>(
        '/api/patients/',
        {
          method: 'POST',
          body: JSON.stringify(patientPayload),
        },
        { hospitalId: requestHospitalId }
      );
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setSuccess(`Patient ${created.patient_number} registered.`);
      setShowQuickRegister(false);
      setRegPatientNumber('');
      setRegFirstName('');
      setRegLastName('');
      setRegPhone('');
      await loadClinicData();
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setSelectedPatient(created.id);
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setError(err instanceof Error ? err.message : 'Failed to register patient.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId) setSubmitting(false);
    }
  };

  const handleBookAppointment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !selectedPatient || !selectedDoctor || !apptTime || submitting) return;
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
            appointment_time: apptTime.length === 5 ? `${apptTime}:00` : apptTime,
            booking_source: bookingSource,
            reason: bookingReason.trim(),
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
      setBookingReason('');
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to book appointment.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRescheduleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !rescheduleAppt || submitting) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/clinic/appointments/${rescheduleAppt.id}/`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            appointment_date: reschedDate,
            appointment_time: reschedTime.length === 5 ? `${reschedTime}:00` : reschedTime,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Appointment rescheduled.');
      setRescheduleAppt(null);
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reschedule appointment.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !cancelAppt || !cancelReason.trim() || submitting) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/clinic/appointments/${cancelAppt.id}/cancel/`,
        {
          method: 'POST',
          body: JSON.stringify({
            cancellation_reason: cancelReason.trim(),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Appointment cancelled.');
      setCancelAppt(null);
      setCancelReason('');
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel appointment.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelVisitSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !cancelVisit || submitting) return;
    if (!cancelVisitReason.trim()) {
      setError('Cancellation reason is required.');
      return;
    }
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/patient-visits/${cancelVisit.id}/cancel/`,
        {
          method: 'POST',
          body: JSON.stringify({
            reason: cancelVisitReason.trim(),
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setSuccess(`Visit ${cancelVisit.visit_number} cancelled.`);
      setCancelVisit(null);
      setCancelVisitReason('');
      await loadClinicData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel patient visit.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleWalkInCheckIn = async (e: React.FormEvent) => {
    e.preventDefault();
    const requestHospitalId = activeHospitalId;
    if (!requestHospitalId || !walkInPatient || submitting) return;
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      const visit = await apiFetch<{ visit_number: string }>(
        '/api/patient-visits/',
        {
          method: 'POST',
          body: JSON.stringify({
            hospital: requestHospitalId,
            patient: walkInPatient,
            visit_type: 'opd',
            visit_date: new Date().toISOString(),
            chief_complaint: walkInComplaint,
          }),
        },
        { hospitalId: requestHospitalId }
      );
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setSuccess(`Walk-in PatientVisit ${visit.visit_number} created and queued.`);
      setWalkInPatient('');
      await loadClinicData();
    } catch (err) {
      if (activeHospitalIdRef.current !== requestHospitalId) return;
      setError(err instanceof Error ? err.message : 'Failed to create walk-in visit.');
    } finally {
      if (activeHospitalIdRef.current === requestHospitalId) setSubmitting(false);
    }
  };

  const handleCheckIn = async (appointmentId: string) => {
    if (submittingActionId) return;
    setSubmittingActionId(appointmentId);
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
    } finally {
      setSubmittingActionId(null);
    }
  };

  const handleCheckout = async (visitId: string, visitNumber: string) => {
    if (submittingActionId) return;
    setSubmittingActionId(visitId);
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
    } finally {
      setSubmittingActionId(null);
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
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Appointments &amp; Check-in</h2>
            <p className="text-[11px] text-[#77778b]">
              Book scheduled slots, manage reschedules/cancellations, check in patients, and complete clinic checkout.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {canManageFrontDesk && (
              <Button
                variant="outline"
                icon={<UserPlus className="w-3.5 h-3.5" />}
                onClick={() => setShowQuickRegister((v) => !v)}
              >
                {showQuickRegister ? 'Close Registration' : 'Quick Register Patient'}
              </Button>
            )}
            <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadClinicData()}>
              Refresh
            </Button>
          </div>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        {canManageFrontDesk && showQuickRegister && (
          <form onSubmit={handleQuickRegisterPatient} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 grid grid-cols-1 sm:grid-cols-6 gap-3 items-end">
            <input value={regPatientNumber} onChange={(e) => setRegPatientNumber(e.target.value)} placeholder="Patient # (auto if blank)" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input required value={regFirstName} onChange={(e) => setRegFirstName(e.target.value)} placeholder="First Name *" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input value={regLastName} onChange={(e) => setRegLastName(e.target.value)} placeholder="Last Name" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <select value={regGender} onChange={(e) => setRegGender(e.target.value as 'male' | 'female' | 'other')} className="h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </select>
            <input required value={regPhone} onChange={(e) => setRegPhone(e.target.value)} placeholder="Phone *" className="h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <Button type="submit" disabled={submitting}>Register &amp; Select</Button>
          </form>
        )}

        {/* Book Appointment Form */}
        {canManageFrontDesk && (
        <>
        <form onSubmit={handleBookAppointment} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3 shadow-sm">
          <div className="grid grid-cols-1 sm:grid-cols-6 gap-3 items-end">
            <div className="sm:col-span-2">
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Search &amp; Select Patient *</label>
              <div className="flex gap-1.5">
                <input
                  value={patientSearch}
                  onChange={(e) => setPatientSearch(e.target.value)}
                  placeholder="Filter..."
                  className="w-28 h-[38px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]"
                />
                <select required value={selectedPatient} onChange={(e) => setSelectedPatient(e.target.value)} className="flex-1 h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                  <option value="">Select Patient...</option>
                  {filteredPatients.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                </select>
              </div>
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Doctor *</label>
              <select required value={selectedDoctor} onChange={(e) => setSelectedDoctor(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="">
                  {doctorDropdownPlaceholder({ loading, error: doctorsLoadError, doctors })}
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
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Date *</label>
              <input type="date" required value={apptDate} onChange={(e) => setApptDate(e.target.value)} className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <Button type="submit" disabled={submitting || !apptTime} icon={<CalendarPlus className="w-3.5 h-3.5" />}>
              {submitting ? 'Booking...' : 'Book Appointment'}
            </Button>
          </div>

          {/* Backend Available Slots */}
          <div className="border-t border-[#eae8f1] pt-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-semibold text-[#202033] flex items-center gap-1">
                <Clock className="w-3.5 h-3.5 text-[#6d4aff]" /> Available Slots:
              </span>
              {!selectedDoctor ? (
                <span className="text-[11px] text-[#77778b]">Select a doctor and date to load slots.</span>
              ) : slotsLoading ? (
                <span className="text-[11px] text-[#77778b]">Loading slots...</span>
              ) : slots.length === 0 ? (
                <span className="text-[11px] text-[#d95766]">No scheduled slots available on {apptDate}.</span>
              ) : (
                slots.map((slot) => (
                  <button
                    key={slot.time}
                    type="button"
                    onClick={() => setApptTime(slot.time)}
                    className={`px-2.5 py-1 rounded-[6px] text-[11px] font-medium border transition-colors ${
                      apptTime === slot.time
                        ? 'bg-[#6d4aff] text-white border-[#6d4aff]'
                        : 'bg-[#f8f7fb] text-[#202033] border-[#dad7e8] hover:border-[#6d4aff]'
                    }`}
                  >
                    {slot.display_time} ({slot.available_capacity} left)
                  </button>
                ))
              )}
            </div>
            <input
              value={bookingReason}
              onChange={(e) => setBookingReason(e.target.value)}
              placeholder="Visit reason (optional)"
              className="w-full sm:w-64 h-[34px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
            />
          </div>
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
        </>
        )}

        {/* Reschedule / Cancel Inline Panels */}
        {rescheduleAppt && (
          <form onSubmit={handleRescheduleSubmit} className="bg-white border border-[#dad7e8] rounded-[12px] p-4 flex flex-wrap items-end gap-3">
            <div className="text-[12px] font-semibold text-[#202033] mr-2">
              Reschedule: {rescheduleAppt.patient_name}
            </div>
            <input type="date" required value={reschedDate} onChange={(e) => setReschedDate(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input type="time" required value={reschedTime} onChange={(e) => setReschedTime(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <Button type="submit" size="sm" disabled={submitting}>Save Reschedule</Button>
            <Button type="button" size="sm" variant="outline" onClick={() => setRescheduleAppt(null)}>Close</Button>
          </form>
        )}

        {cancelAppt && (
          <form onSubmit={handleCancelSubmit} className="bg-white border border-[#f8d7da] rounded-[12px] p-4 flex flex-wrap items-end gap-3">
            <div className="text-[12px] font-semibold text-[#d95766] mr-2">
              Cancel Appointment: {cancelAppt.patient_name}
            </div>
            <input required value={cancelReason} onChange={(e) => setCancelReason(e.target.value)} placeholder="Cancellation reason *" className="flex-1 min-w-[220px] h-[36px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <Button type="submit" size="sm" variant="secondary" disabled={submitting}>Confirm Cancel</Button>
            <Button type="button" size="sm" variant="outline" onClick={() => setCancelAppt(null)}>Close</Button>
          </form>
        )}

        {/* Appointments Table */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
            <span className="font-bold text-[13px] text-[#202033]">Appointments ({filteredAppointments.length})</span>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2.5 top-2.5" />
                <input
                  value={apptSearch}
                  onChange={(e) => setApptSearch(e.target.value)}
                  placeholder="Search patient/doctor/ID..."
                  className="h-[32px] pl-8 pr-2.5 rounded-[7px] border border-[#dad7e8] text-[12px]"
                />
              </div>
              <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="h-[32px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="all">All Statuses</option>
                <option value="pending">Pending</option>
                <option value="confirmed">Confirmed</option>
                <option value="checked_in">Checked In</option>
                <option value="completed">Completed</option>
                <option value="cancelled">Cancelled</option>
              </select>
              <select value={doctorFilter} onChange={(e) => setDoctorFilter(e.target.value)} className="h-[32px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[12px]">
                <option value="all">All Doctors</option>
                {doctors.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
              </select>
              <input type="date" value={dateFilter} onChange={(e) => setDateFilter(e.target.value)} className="h-[32px] px-2 rounded-[7px] border border-[#dad7e8] text-[12px]" />
            </div>
          </div>
          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading appointments...</div>
          ) : filteredAppointments.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No appointments found.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Patient</th>
                    <th className="py-2.5 px-4">Doctor</th>
                    <th className="py-2.5 px-4">Date &amp; Time</th>
                    <th className="py-2.5 px-4">Source</th>
                    <th className="py-2.5 px-4">Status</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {filteredAppointments.map((a) => (
                    <tr key={a.id}>
                      <td className="py-2.5 px-4 font-semibold text-[#202033]">
                        {a.patient_name || a.patient}
                        {a.reason && <span className="block text-[10px] font-normal text-[#77778b]">{a.reason}</span>}
                      </td>
                      <td className="py-2.5 px-4">{a.doctor_name || a.doctor}</td>
                      <td className="py-2.5 px-4">{a.appointment_date} {a.appointment_time.slice(0, 5)}</td>
                      <td className="py-2.5 px-4 uppercase text-[10px] text-[#77778b]">{a.booking_source}</td>
                      <td className="py-2.5 px-4"><Badge variant={a.status === 'completed' ? 'active' : a.status === 'cancelled' ? 'suspended' : 'neutral'}>{a.status}</Badge></td>
                      <td className="py-2.5 px-4 text-right space-x-1.5">
                        {canManageFrontDesk && a.status === 'confirmed' && !a.patient_visit && (
                          <Button
                            size="sm"
                            variant="secondary"
                            icon={<CheckCircle className="w-3 h-3" />}
                            disabled={submittingActionId === a.id}
                            onClick={() => void handleCheckIn(a.id)}
                          >
                            {submittingActionId === a.id ? 'Checking in...' : 'Check-in'}
                          </Button>
                        )}
                        {canManageFrontDesk && (a.status === 'pending' || a.status === 'confirmed') && (
                          <Button
                            size="sm"
                            variant="outline"
                            icon={<Pencil className="w-3 h-3" />}
                            onClick={() => {
                              setRescheduleAppt(a);
                              setReschedDate(a.appointment_date);
                              setReschedTime(a.appointment_time.slice(0, 5));
                            }}
                          >
                            Reschedule
                          </Button>
                        )}
                        {canManageFrontDesk && (a.status === 'pending' || a.status === 'confirmed' || a.status === 'checked_in') && (
                          <Button
                            size="sm"
                            variant="outline"
                            icon={<XCircle className="w-3 h-3" />}
                            onClick={() => {
                              setCancelAppt(a);
                              setCancelReason('');
                            }}
                          >
                            Cancel
                          </Button>
                        )}
                        {a.patient_visit && <span className="text-[10px] font-mono text-[#77778b] ml-1">Visit Linked</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Active PatientVisits */}
        {cancelVisit && (
          <form onSubmit={handleCancelVisitSubmit} className="bg-white border border-[#f8d7da] rounded-[12px] p-4 flex flex-wrap items-end gap-3">
            <div className="text-[12px] font-semibold text-[#d95766] mr-2">
              Cancel Visit: {cancelVisit.visit_number}
            </div>
            <input
              required
              value={cancelVisitReason}
              onChange={(e) => setCancelVisitReason(e.target.value)}
              placeholder="Cancellation reason *"
              className="flex-1 min-w-[220px] h-[36px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
            />
            <Button type="submit" size="sm" variant="secondary" disabled={submitting || !cancelVisitReason.trim()}>
              {submitting ? 'Cancelling...' : 'Confirm Cancel Visit'}
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => setCancelVisit(null)}>Close</Button>
          </form>
        )}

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
                      <td className="py-2.5 px-4">
                        <Badge variant={v.status === 'completed' ? 'active' : v.status === 'cancelled' ? 'suspended' : 'inactive'}>
                          {v.status}
                        </Badge>
                        {v.status === 'cancelled' && v.cancellation_reason && (
                          <div className="text-[11px] text-[#d95766] mt-1">
                            Reason: {v.cancellation_reason}
                          </div>
                        )}
                        {v.status === 'cancelled' && v.cancelled_at && (
                          <div className="text-[10px] text-[#77778b] mt-0.5">
                            {new Date(v.cancelled_at).toLocaleString()}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-4 text-right">
                        {canManageFrontDesk && v.status !== 'completed' && v.status !== 'cancelled' && (
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              size="sm"
                              variant="primary"
                              icon={<CheckCircle className="w-3 h-3" />}
                              disabled={submittingActionId === v.id}
                              onClick={() => void handleCheckout(v.id, v.visit_number)}
                            >
                              {submittingActionId === v.id ? 'Checking out...' : 'Checkout'}
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              icon={<XCircle className="w-3 h-3" />}
                              disabled={submitting || submittingActionId === v.id}
                              onClick={() => {
                                setCancelVisit(v);
                                setCancelVisitReason('');
                              }}
                            >
                              Cancel
                            </Button>
                          </div>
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
