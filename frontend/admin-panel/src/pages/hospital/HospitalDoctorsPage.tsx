import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CalendarClock,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Stethoscope,
  Trash2,
} from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { useAuth } from '../../context/AuthContext';
import { apiFetch, unwrapList } from '../../services/apiClient';
import { canManageDoctorsForRole } from '../../services/rbacFlow.js';
import { staffService } from '../../services/staffService';
import { EmployeeItem } from '../../types/staff';

interface DoctorDepartmentItem {
  id: string;
  hospital_id: string;
  name: string;
  description: string;
  is_active: boolean;
}

interface DoctorItem {
  id: string;
  hospital: string;
  department: string;
  employee: string | null;
  doctor_code: string;
  first_name: string;
  last_name: string;
  gender: 'male' | 'female' | 'other';
  phone: string;
  email: string;
  registration_number: string;
  qualifications: string;
  experience_years: number;
  employment_type: 'full_time' | 'part_time' | 'visiting' | 'consultant';
  consultation_fee: string;
  follow_up_fee: string;
  status: 'active' | 'inactive' | 'on_leave' | 'suspended';
}

interface DoctorScheduleItem {
  id: string;
  hospital: string;
  doctor: string;
  doctor_name: string;
  weekday: number;
  weekday_display: string;
  start_time: string;
  end_time: string;
  slot_minutes: 15 | 30 | 45;
  max_patients: number;
  valid_from: string;
  valid_to: string | null;
  is_available: boolean;
}

const WEEKDAYS = [
  { value: 0, label: 'Monday' },
  { value: 1, label: 'Tuesday' },
  { value: 2, label: 'Wednesday' },
  { value: 3, label: 'Thursday' },
  { value: 4, label: 'Friday' },
  { value: 5, label: 'Saturday' },
  { value: 6, label: 'Sunday' },
];

export const HospitalDoctorsPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId, activeEmployment, isPlatformSuperAdmin } = useAuth();
  const canManageDoctors = canManageDoctorsForRole(activeEmployment?.role ?? null, isPlatformSuperAdmin);

  const [doctors, setDoctors] = useState<DoctorItem[]>([]);
  const [departments, setDepartments] = useState<DoctorDepartmentItem[]>([]);
  const [employees, setEmployees] = useState<EmployeeItem[]>([]);
  const [schedules, setSchedules] = useState<DoctorScheduleItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [scheduleDoctorFilter, setScheduleDoctorFilter] = useState<string>('all');

  // Doctor Create / Edit state
  const [editingDoctor, setEditingDoctor] = useState<DoctorItem | null>(null);
  const [selectedEmployeeId, setSelectedEmployeeId] = useState('');
  const [departmentId, setDepartmentId] = useState('');
  const [doctorCode, setDoctorCode] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [gender, setGender] = useState<'male' | 'female' | 'other'>('male');
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [qualifications, setQualifications] = useState('');
  const [experienceYears, setExperienceYears] = useState(0);
  const [employmentType, setEmploymentType] = useState<
    'full_time' | 'part_time' | 'visiting' | 'consultant'
  >('full_time');
  const [consultationFee, setConsultationFee] = useState('500.00');
  const [followUpFee, setFollowUpFee] = useState('300.00');
  const [doctorStatus, setDoctorStatus] = useState<
    'active' | 'inactive' | 'on_leave' | 'suspended'
  >('active');
  const [submittingDoctor, setSubmittingDoctor] = useState(false);

  // Quick Doctor Department creation (Hospital Admin only)
  const [newDoctorDeptName, setNewDoctorDeptName] = useState('');
  const [newDoctorDeptDesc, setNewDoctorDeptDesc] = useState('');
  const [creatingDoctorDept, setCreatingDoctorDept] = useState(false);

  // Schedule Create / Edit state
  const [editingSchedule, setEditingSchedule] = useState<DoctorScheduleItem | null>(null);
  const [pendingDeleteSchedule, setPendingDeleteSchedule] = useState<{ id: string; label: string } | null>(null);
  const [deletingSchedule, setDeletingSchedule] = useState(false);
  const [schedDoctorId, setSchedDoctorId] = useState('');
  const [weekday, setWeekday] = useState<number>(0);
  const [startTime, setStartTime] = useState('09:00');
  const [endTime, setEndTime] = useState('13:00');
  const [slotMinutes, setSlotMinutes] = useState<15 | 30 | 45>(15);
  const [maxPatients, setMaxPatients] = useState<number>(16);
  const [validFrom, setValidFrom] = useState(() => new Date().toISOString().slice(0, 10));
  const [validTo, setValidTo] = useState('');
  const [isAvailable, setIsAvailable] = useState(true);
  const [submittingSchedule, setSubmittingSchedule] = useState(false);

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const loadSeqRef = useRef(0);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    loadSeqRef.current += 1;
    setDoctors([]);
    setDepartments([]);
    setEmployees([]);
    setSchedules([]);
    setEditingDoctor(null);
    setSelectedEmployeeId('');
    setDepartmentId('');
    setDoctorCode('');
    setFirstName('');
    setLastName('');
    setPhone('');
    setEmail('');
    setQualifications('');
    setExperienceYears(0);
    setEditingSchedule(null);
    setSchedDoctorId('');
    setScheduleDoctorFilter('all');
    setSearchTerm('');
    setStatusFilter('all');
    setNewDoctorDeptName('');
    setNewDoctorDeptDesc('');
    setError(null);
    setSuccess(null);
  }, [activeHospitalId]);

  const loadData = useCallback(async () => {
    const reqSeq = ++loadSeqRef.current;
    const reqHospitalId = activeHospitalId;
    setError(null);
    if (!reqHospitalId) {
      setDoctors([]);
      setDepartments([]);
      setEmployees([]);
      setSchedules([]);
      setLoading(false);
      setError('No active hospital selected.');
      return;
    }

    setLoading(true);
    try {
      const [docRes, deptRes, empRes, schedRes] = await Promise.all([
        apiFetch<DoctorItem[] | { results: DoctorItem[] }>(
          canManageDoctors ? '/api/doctors/?include_inactive=true' : '/api/doctors/',
          { method: 'GET' },
          { hospitalId: reqHospitalId }
        ),
        apiFetch<DoctorDepartmentItem[] | { results: DoctorDepartmentItem[] }>(
          '/api/doctor-departments/',
          { method: 'GET' },
          { hospitalId: reqHospitalId }
        ),
        canManageDoctors
          ? staffService.listEmployees(reqHospitalId)
          : Promise.resolve([] as EmployeeItem[]),
        apiFetch<DoctorScheduleItem[] | { results: DoctorScheduleItem[] }>(
          '/api/clinic/schedules/',
          { method: 'GET' },
          { hospitalId: reqHospitalId }
        ),
      ]);

      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }

      const docList = unwrapList(docRes);
      const deptList = unwrapList(deptRes);
      setDoctors(docList);
      setDepartments(deptList);
      setEmployees(empRes);
      setSchedules(unwrapList(schedRes));

      setDepartmentId((prev) =>
        prev && deptList.some((d) => d.id === prev) ? prev : (deptList[0]?.id ?? '')
      );
    } catch (err) {
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setError(err instanceof Error ? err.message : 'Failed to load doctor and schedule data.');
    } finally {
      if (reqSeq === loadSeqRef.current && activeHospitalIdRef.current === reqHospitalId) {
        setLoading(false);
      }
    }
  }, [activeHospitalId, canManageDoctors]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const linkedEmployeeIds = useMemo(
    () => new Set(doctors.map((d) => d.employee).filter(Boolean)),
    [doctors]
  );

  const eligibleEmployees = useMemo(
    () =>
      employees.filter(
        (emp) =>
          emp.role === 'doctor' &&
          emp.approval_status === 'approved' &&
          emp.employment_status === 'active' &&
          (!linkedEmployeeIds.has(emp.id) || editingDoctor?.employee === emp.id)
      ),
    [employees, linkedEmployeeIds, editingDoctor]
  );

  const deptNameById = useMemo(() => {
    const map = new Map<string, string>();
    departments.forEach((d) => map.set(d.id, d.name));
    return map;
  }, [departments]);

  const filteredDoctors = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return doctors.filter((d) => {
      if (statusFilter !== 'all' && d.status !== statusFilter) return false;
      if (!q) return true;
      const fullName = `${d.first_name} ${d.last_name}`.toLowerCase();
      return (
        fullName.includes(q) ||
        d.doctor_code.toLowerCase().includes(q) ||
        d.phone.toLowerCase().includes(q)
      );
    });
  }, [doctors, searchTerm, statusFilter]);

  const filteredSchedules = useMemo(() => {
    if (scheduleDoctorFilter === 'all') return schedules;
    return schedules.filter((s) => s.doctor === scheduleDoctorFilter);
  }, [schedules, scheduleDoctorFilter]);

  const resetDoctorForm = () => {
    setEditingDoctor(null);
    setSelectedEmployeeId('');
    setDoctorCode('');
    setFirstName('');
    setLastName('');
    setGender('male');
    setPhone('');
    setEmail('');
    setQualifications('');
    setExperienceYears(0);
    setEmploymentType('full_time');
    setConsultationFee('500.00');
    setFollowUpFee('300.00');
    setDoctorStatus('active');
  };

  const handleSelectEmployee = (empId: string) => {
    setSelectedEmployeeId(empId);
    const emp = employees.find((e) => e.id === empId);
    if (emp && !editingDoctor) {
      setFirstName(emp.user_details?.first_name || '');
      setLastName(emp.user_details?.last_name || '');
      setEmail(emp.user_details?.email || '');
      setPhone(emp.user_details?.phone || '');
    }
  };

  const handleStartEditDoctor = (doc: DoctorItem) => {
    setEditingDoctor(doc);
    setSelectedEmployeeId(doc.employee || '');
    setDepartmentId(doc.department);
    setDoctorCode(doc.doctor_code);
    setFirstName(doc.first_name);
    setLastName(doc.last_name || '');
    setGender(doc.gender);
    setPhone(doc.phone);
    setEmail(doc.email || '');
    setQualifications(doc.qualifications || '');
    setExperienceYears(doc.experience_years || 0);
    setEmploymentType(doc.employment_type);
    setConsultationFee(doc.consultation_fee);
    setFollowUpFee(doc.follow_up_fee);
    setDoctorStatus(doc.status);
  };

  const handleCreateDoctorDepartment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !newDoctorDeptName.trim() || creatingDoctorDept) return;
    setCreatingDoctorDept(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await apiFetch<DoctorDepartmentItem>(
        '/api/admin/doctor-departments/',
        {
          method: 'POST',
          body: JSON.stringify({
            name: newDoctorDeptName.trim(),
            description: newDoctorDeptDesc.trim(),
            is_active: true,
          }),
        },
        { hospitalId: activeHospitalId }
      );
      setNewDoctorDeptName('');
      setNewDoctorDeptDesc('');
      setSuccess(`Doctor department '${created.name}' created.`);
      await loadData();
      setDepartmentId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create doctor department.');
    } finally {
      setCreatingDoctorDept(false);
    }
  };

  const handleSaveDoctor = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || submittingDoctor) return;
    setSubmittingDoctor(true);
    setError(null);
    setSuccess(null);

    const payload = {
      department: departmentId,
      employee: selectedEmployeeId || null,
      doctor_code: doctorCode.trim(),
      first_name: firstName.trim(),
      last_name: lastName.trim(),
      gender,
      phone: phone.trim(),
      email: email.trim(),
      qualifications: qualifications.trim(),
      experience_years: Number(experienceYears),
      employment_type: employmentType,
      consultation_fee: consultationFee,
      follow_up_fee: followUpFee,
      status: doctorStatus,
    };

    try {
      if (editingDoctor) {
        await apiFetch(
          `/api/doctors/${editingDoctor.id}/?include_inactive=true`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Doctor profile ${payload.first_name} ${payload.last_name} updated.`);
      } else {
        await apiFetch(
          '/api/doctors/',
          { method: 'POST', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess(`Doctor profile ${payload.first_name} ${payload.last_name} created.`);
      }
      resetDoctorForm();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save doctor profile.');
    } finally {
      setSubmittingDoctor(false);
    }
  };

  const resetScheduleForm = () => {
    setEditingSchedule(null);
    setSchedDoctorId('');
    setWeekday(0);
    setStartTime('09:00');
    setEndTime('13:00');
    setSlotMinutes(15);
    setMaxPatients(16);
    setValidFrom(new Date().toISOString().slice(0, 10));
    setValidTo('');
    setIsAvailable(true);
  };

  const handleStartEditSchedule = (sched: DoctorScheduleItem) => {
    setEditingSchedule(sched);
    setSchedDoctorId(sched.doctor);
    setWeekday(sched.weekday);
    setStartTime(sched.start_time.slice(0, 5));
    setEndTime(sched.end_time.slice(0, 5));
    setSlotMinutes(sched.slot_minutes);
    setMaxPatients(sched.max_patients);
    setValidFrom(sched.valid_from);
    setValidTo(sched.valid_to || '');
    setIsAvailable(sched.is_available);
  };

  const handleSaveSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeHospitalId || !schedDoctorId || submittingSchedule) return;
    setError(null);
    setSuccess(null);

    if (endTime <= startTime) {
      setError('Schedule end time must be later than start time.');
      return;
    }
    if (validTo && validTo < validFrom) {
      setError('Schedule valid-to date cannot be earlier than valid-from date.');
      return;
    }

    setSubmittingSchedule(true);
    const payload = {
      hospital: activeHospitalId,
      doctor: schedDoctorId,
      weekday: Number(weekday),
      start_time: startTime.length === 5 ? `${startTime}:00` : startTime,
      end_time: endTime.length === 5 ? `${endTime}:00` : endTime,
      slot_minutes: Number(slotMinutes),
      max_patients: Number(maxPatients),
      valid_from: validFrom,
      valid_to: validTo || null,
      is_available: isAvailable,
    };

    try {
      if (editingSchedule) {
        await apiFetch(
          `/api/clinic/schedules/${editingSchedule.id}/`,
          { method: 'PATCH', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess('Doctor schedule updated.');
      } else {
        await apiFetch(
          '/api/clinic/schedules/',
          { method: 'POST', body: JSON.stringify(payload) },
          { hospitalId: activeHospitalId }
        );
        setSuccess('Doctor schedule created.');
      }
      resetScheduleForm();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save doctor schedule.');
    } finally {
      setSubmittingSchedule(false);
    }
  };

  const handleDeleteSchedule = async (scheduleId: string) => {
    if (!activeHospitalId) return;
    setDeletingSchedule(true);
    setError(null);
    setSuccess(null);
    try {
      await apiFetch(
        `/api/clinic/schedules/${scheduleId}/`,
        { method: 'DELETE' },
        { hospitalId: activeHospitalId }
      );
      setSuccess('Doctor schedule deleted.');
      if (editingSchedule?.id === scheduleId) resetScheduleForm();
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete doctor schedule.');
    } finally {
      setDeletingSchedule(false);
      setPendingDeleteSchedule(null);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle={canManageDoctors ? 'Doctor & Schedule Management' : 'Doctor Directory & Availability'}
    >
      <div className="flex flex-col gap-5 max-w-[1440px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Doctor Profiles &amp; OPD Schedules</h2>
            <p className="text-[11px] text-[#77778b]">
              Link approved doctor employees to clinical profiles, manage fees, and configure weekly OPD schedules.
            </p>
          </div>
          <Button variant="outline" icon={<RefreshCw className="w-3.5 h-3.5" />} onClick={() => void loadData()}>
            Refresh
          </Button>
        </div>

        {success && <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">{success}</div>}
        {error && <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">{error}</div>}

        {/* Create Doctor Department (Hospital Admin) */}
        {canManageDoctors && (
          <form onSubmit={handleCreateDoctorDepartment} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 flex flex-wrap items-end gap-3 shadow-sm">
            <div className="flex-1 min-w-[180px]">
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">New Doctor Department *</label>
              <input
                required
                value={newDoctorDeptName}
                onChange={(e) => setNewDoctorDeptName(e.target.value)}
                placeholder="e.g. Cardiology, General Medicine"
                className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
              />
            </div>
            <div className="flex-1 min-w-[200px]">
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Description (optional)</label>
              <input
                value={newDoctorDeptDesc}
                onChange={(e) => setNewDoctorDeptDesc(e.target.value)}
                placeholder="Clinical specialty unit"
                className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
              />
            </div>
            <Button type="submit" variant="outline" disabled={creatingDoctorDept || !activeHospitalId} icon={<Plus className="w-3.5 h-3.5" />}>
              {creatingDoctorDept ? 'Adding...' : 'Add Doctor Department'}
            </Button>
          </form>
        )}

        {/* Create / Edit Doctor Form */}
        {canManageDoctors && (
        <form onSubmit={handleSaveDoctor} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between border-b border-[#eae8f1] pb-2">
            <h3 className="text-[13px] font-bold text-[#202033] flex items-center gap-2">
              <Stethoscope className="w-4 h-4 text-[#6d4aff]" />
              <span>{editingDoctor ? `Edit Doctor: ${editingDoctor.first_name} ${editingDoctor.last_name}` : 'Create / Link Doctor Profile'}</span>
            </h3>
            {editingDoctor && (
              <Button size="sm" variant="outline" onClick={resetDoctorForm}>
                Cancel Edit
              </Button>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <div>
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Link Doctor Employee</label>
              <select
                value={selectedEmployeeId}
                onChange={(e) => handleSelectEmployee(e.target.value)}
                className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
              >
                <option value="">Optional: Unlinked / Select Employee...</option>
                {eligibleEmployees.map((emp) => (
                  <option key={emp.id} value={emp.id}>
                    {emp.user_details?.full_name || emp.employee_id} ({emp.employee_id})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Doctor Department *</label>
              <select
                required
                value={departmentId}
                onChange={(e) => setDepartmentId(e.target.value)}
                className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
              >
                <option value="">Select Department...</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>{d.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Doctor Code *</label>
              <input
                required
                value={doctorCode}
                onChange={(e) => setDoctorCode(e.target.value)}
                placeholder="e.g. DOC-001"
                className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]"
              />
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-[#77778b] mb-1">Status</label>
              <select
                value={doctorStatus}
                onChange={(e) => setDoctorStatus(e.target.value as 'active' | 'inactive' | 'on_leave' | 'suspended')}
                className="w-full h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
              >
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
                <option value="on_leave">On Leave</option>
                <option value="suspended">Suspended</option>
              </select>
            </div>

            <input required value={firstName} onChange={(e) => setFirstName(e.target.value)} placeholder="First Name *" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input value={lastName} onChange={(e) => setLastName(e.target.value)} placeholder="Last Name" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <select value={gender} onChange={(e) => setGender(e.target.value as 'male' | 'female' | 'other')} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </select>
            <input required value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone * (+880...)" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />

            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input value={qualifications} onChange={(e) => setQualifications(e.target.value)} placeholder="Qualifications (MBBS, FCPS)" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <select value={employmentType} onChange={(e) => setEmploymentType(e.target.value as 'full_time' | 'part_time' | 'visiting' | 'consultant')} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="full_time">Full Time</option>
              <option value="part_time">Part Time</option>
              <option value="visiting">Visiting</option>
              <option value="consultant">Consultant</option>
            </select>
            <div className="flex gap-2">
              <input value={consultationFee} onChange={(e) => setConsultationFee(e.target.value)} placeholder="Consult Fee" className="w-1/2 h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input value={followUpFee} onChange={(e) => setFollowUpFee(e.target.value)} placeholder="Follow-up Fee" className="w-1/2 h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
          </div>
          <div className="flex justify-end">
            <Button type="submit" disabled={submittingDoctor || !activeHospitalId} icon={<Plus className="w-3.5 h-3.5" />}>
              {submittingDoctor ? 'Saving...' : editingDoctor ? 'Update Doctor Profile' : 'Create Doctor Profile'}
            </Button>
          </div>
        </form>
        )}

        {/* Doctors Directory */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex flex-wrap items-center justify-between gap-2">
            <span className="font-bold text-[13px] text-[#202033]">Doctors ({filteredDoctors.length})</span>
            <div className="flex items-center gap-2">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[#a2a0b0] absolute left-2.5 top-2.5" />
                <input
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  placeholder="Search name, code, phone..."
                  className="h-[32px] pl-8 pr-2.5 rounded-[7px] border border-[#dad7e8] text-[12px]"
                />
              </div>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="h-[32px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[12px]"
              >
                <option value="all">All Statuses</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
                <option value="on_leave">On Leave</option>
                <option value="suspended">Suspended</option>
              </select>
            </div>
          </div>

          {loading ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">Loading doctors...</div>
          ) : filteredDoctors.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No doctors match the current filters.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Code</th>
                    <th className="py-2.5 px-4">Name</th>
                    <th className="py-2.5 px-4">Department</th>
                    <th className="py-2.5 px-4">Fee</th>
                    <th className="py-2.5 px-4">Status</th>
                    {canManageDoctors && <th className="py-2.5 px-4 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {filteredDoctors.map((d) => (
                    <tr key={d.id}>
                      <td className="py-2.5 px-4 font-mono font-semibold">{d.doctor_code}</td>
                      <td className="py-2.5 px-4 font-semibold">
                        Dr. {d.first_name} {d.last_name}
                        <span className="block text-[10px] font-normal text-[#77778b]">{d.qualifications || d.phone}</span>
                      </td>
                      <td className="py-2.5 px-4">{deptNameById.get(d.department) || d.department}</td>
                      <td className="py-2.5 px-4">{d.consultation_fee}</td>
                      <td className="py-2.5 px-4">
                        <Badge variant={d.status === 'active' ? 'active' : d.status === 'suspended' ? 'suspended' : 'inactive'}>
                          {d.status}
                        </Badge>
                      </td>
                      {canManageDoctors && (
                      <td className="py-2.5 px-4 text-right">
                        <Button size="sm" variant="outline" icon={<Pencil className="w-3 h-3" />} onClick={() => handleStartEditDoctor(d)}>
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

        {/* Schedule Management */}
        {canManageDoctors && (
        <form onSubmit={handleSaveSchedule} className="bg-white border border-[#eae8f1] rounded-[12px] p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between border-b border-[#eae8f1] pb-2">
            <h3 className="text-[13px] font-bold text-[#202033] flex items-center gap-2">
              <CalendarClock className="w-4 h-4 text-[#6d4aff]" />
              <span>{editingSchedule ? `Edit Schedule (${editingSchedule.doctor_name})` : 'Create Doctor OPD Schedule'}</span>
            </h3>
            {editingSchedule && (
              <Button size="sm" variant="outline" onClick={resetScheduleForm}>
                Cancel Edit
              </Button>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <select required value={schedDoctorId} onChange={(e) => setSchedDoctorId(e.target.value)} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              <option value="">Select Active Doctor *</option>
              {doctors.filter((d) => d.status === 'active').map((d) => (
                <option key={d.id} value={d.id}>Dr. {d.first_name} {d.last_name} ({d.doctor_code})</option>
              ))}
            </select>
            <select value={weekday} onChange={(e) => setWeekday(Number(e.target.value))} className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
              {WEEKDAYS.map((w) => (
                <option key={w.value} value={w.value}>{w.label}</option>
              ))}
            </select>
            <div className="flex gap-2">
              <input type="time" required value={startTime} onChange={(e) => setStartTime(e.target.value)} className="w-1/2 h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
              <input type="time" required value={endTime} onChange={(e) => setEndTime(e.target.value)} className="w-1/2 h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>
            <div className="flex gap-2">
              <select value={slotMinutes} onChange={(e) => setSlotMinutes(Number(e.target.value) as 15 | 30 | 45)} className="w-1/2 h-[36px] px-2 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]">
                <option value={15}>15 min</option>
                <option value={30}>30 min</option>
                <option value={45}>45 min</option>
              </select>
              <input type="number" min={1} required value={maxPatients} onChange={(e) => setMaxPatients(Number(e.target.value))} placeholder="Max" className="w-1/2 h-[36px] px-2 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            </div>

            <input type="date" required value={validFrom} onChange={(e) => setValidFrom(e.target.value)} title="Valid from" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <input type="date" value={validTo} onChange={(e) => setValidTo(e.target.value)} title="Valid to (optional)" className="h-[36px] px-2.5 rounded-[8px] border border-[#dad7e8] text-[12px]" />
            <label className="flex items-center gap-2 text-[12px] text-[#202033]">
              <input type="checkbox" checked={isAvailable} onChange={(e) => setIsAvailable(e.target.checked)} />
              <span>Available for booking</span>
            </label>
            <Button type="submit" disabled={submittingSchedule || !activeHospitalId} icon={<Plus className="w-3.5 h-3.5" />}>
              {submittingSchedule ? 'Saving...' : editingSchedule ? 'Update Schedule' : 'Add Schedule'}
            </Button>
          </div>
        </form>
        )}

        {/* Schedules Table */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="px-4 py-3 border-b border-[#eae8f1] flex items-center justify-between gap-2">
            <span className="font-bold text-[13px] text-[#202033]">Configured OPD Schedules ({filteredSchedules.length})</span>
            <select
              value={scheduleDoctorFilter}
              onChange={(e) => setScheduleDoctorFilter(e.target.value)}
              className="h-[32px] px-2 rounded-[7px] border border-[#dad7e8] bg-white text-[12px]"
            >
              <option value="all">All Doctors</option>
              {doctors.map((d) => (
                <option key={d.id} value={d.id}>Dr. {d.first_name} {d.last_name}</option>
              ))}
            </select>
          </div>
          {filteredSchedules.length === 0 ? (
            <div className="p-6 text-center text-[12px] text-[#77778b]">No schedules configured yet.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-[12px]">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase text-[#77778b]">
                    <th className="py-2.5 px-4">Doctor</th>
                    <th className="py-2.5 px-4">Day</th>
                    <th className="py-2.5 px-4">Hours</th>
                    <th className="py-2.5 px-4">Slot / Max</th>
                    <th className="py-2.5 px-4">Validity</th>
                    <th className="py-2.5 px-4">Status</th>
                    {canManageDoctors && <th className="py-2.5 px-4 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1]">
                  {filteredSchedules.map((s) => (
                    <tr key={s.id}>
                      <td className="py-2.5 px-4 font-semibold">{s.doctor_name}</td>
                      <td className="py-2.5 px-4">{s.weekday_display}</td>
                      <td className="py-2.5 px-4 font-mono">{s.start_time.slice(0, 5)} – {s.end_time.slice(0, 5)}</td>
                      <td className="py-2.5 px-4">{s.slot_minutes}m / {s.max_patients}</td>
                      <td className="py-2.5 px-4 text-[11px]">{s.valid_from} → {s.valid_to || 'Ongoing'}</td>
                      <td className="py-2.5 px-4"><Badge variant={s.is_available ? 'active' : 'inactive'}>{s.is_available ? 'Available' : 'Paused'}</Badge></td>
                      {canManageDoctors && (
                      <td className="py-2.5 px-4 text-right space-x-2">
                        <Button size="sm" variant="outline" icon={<Pencil className="w-3 h-3" />} onClick={() => handleStartEditSchedule(s)}>
                          Edit
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          icon={<Trash2 className="w-3 h-3" />}
                          onClick={() =>
                            setPendingDeleteSchedule({
                              id: s.id,
                              label: `${s.doctor_name} (${s.weekday_display} ${s.start_time.slice(0, 5)}–${s.end_time.slice(0, 5)})`,
                            })
                          }
                        >
                          Delete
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
      <ConfirmDialog
        open={Boolean(pendingDeleteSchedule)}
        title="Delete Doctor Schedule"
        description={`Are you sure you want to delete the schedule for ${pendingDeleteSchedule?.label ?? 'this doctor'}? Schedules with active or upcoming appointments cannot be deleted and should be paused instead.`}
        confirmLabel="Delete Schedule"
        variant="danger"
        isLoading={deletingSchedule}
        onConfirm={() => {
          if (pendingDeleteSchedule) {
            void handleDeleteSchedule(pendingDeleteSchedule.id);
          }
        }}
        onCancel={() => {
          if (!deletingSchedule) {
            setPendingDeleteSchedule(null);
          }
        }}
      />
    </DashboardLayout>
  );
};
