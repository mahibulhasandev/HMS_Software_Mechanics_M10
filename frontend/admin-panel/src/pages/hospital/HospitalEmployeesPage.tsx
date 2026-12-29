import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  Plus,
  RefreshCw,
  Search,
  UserCheck,
  UserX,
  X,
} from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { Badge, BadgeVariant } from '../../components/common/Badge';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { useAuth } from '../../context/AuthContext';
import { StaffServiceError, staffService } from '../../services/staffService';
import { createDoctorProfileAndRefresh, getDoctorProfileRowState } from '../../services/doctorProfileFlow.js';
import { EmployeeRole } from '../../types/auth';
import {
  CreateDoctorProfilePayload,
  DepartmentItem,
  DoctorDepartmentItem,
  DoctorProfileItem,
  EmployeeItem,
  EmploymentStatus,
} from '../../types/staff';

const ONBOARDABLE_ROLES: Array<{ value: Exclude<EmployeeRole, 'hospital_admin'>; label: string }> = [
  { value: 'doctor', label: 'Doctor' },
  { value: 'nurse', label: 'Nurse' },
  { value: 'receptionist', label: 'Receptionist' },
  { value: 'pharmacist', label: 'Pharmacist' },
  { value: 'lab_technician', label: 'Laboratory Technician' },
  { value: 'accountant', label: 'Accountant' },
  { value: 'blood_bank_staff', label: 'Blood Bank Staff' },
  { value: 'general_staff', label: 'General Staff' },
];

const EMPLOYMENT_STATUS_OPTIONS: Array<{ value: EmploymentStatus; label: string }> = [
  { value: 'active', label: 'Active' },
  { value: 'on_leave', label: 'On Leave' },
  { value: 'suspended', label: 'Suspended' },
  { value: 'resigned', label: 'Resigned' },
  { value: 'terminated', label: 'Terminated' },
];

function approvalVariant(status: string): BadgeVariant {
  if (status === 'approved') return 'active';
  if (status === 'pending') return 'inactive';
  return 'suspended';
}

function employmentVariant(status: string): BadgeVariant {
  if (status === 'active') return 'active';
  if (status === 'on_leave') return 'inactive';
  if (status === 'suspended' || status === 'terminated') return 'suspended';
  return 'neutral';
}

export const HospitalEmployeesPage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId, user } = useAuth();

  const [employees, setEmployees] = useState<EmployeeItem[]>([]);
  const [departments, setDepartments] = useState<DepartmentItem[]>([]);
  const [doctorDepartments, setDoctorDepartments] = useState<DoctorDepartmentItem[]>([]);
  const [doctorProfiles, setDoctorProfiles] = useState<DoctorProfileItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState('');

  const [bannerSuccess, setBannerSuccess] = useState<string | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [busyEmployeeId, setBusyEmployeeId] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<
    | { kind: 'reject'; emp: EmployeeItem }
    | { kind: 'status'; emp: EmployeeItem; nextStatus: EmploymentStatus }
    | null
  >(null);

  // Create Staff Form State
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [employeeId, setEmployeeId] = useState('');
  const [designation, setDesignation] = useState('');
  const [role, setRole] = useState<Exclude<EmployeeRole, 'hospital_admin'>>('doctor');
  const [departmentId, setDepartmentId] = useState('');
  const [autoApprove, setAutoApprove] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [profileEmployee, setProfileEmployee] = useState<EmployeeItem | null>(null);
  const [profileDraft, setProfileDraft] = useState({
    doctorCode: '', firstName: '', lastName: '', gender: '', phone: '', department: '',
  });
  const [profileError, setProfileError] = useState<string | null>(null);
  const [creatingProfile, setCreatingProfile] = useState(false);

  const activeHospitalIdRef = useRef<string | null>(activeHospitalId);
  const loadSeqRef = useRef(0);

  useEffect(() => {
    activeHospitalIdRef.current = activeHospitalId;
    loadSeqRef.current += 1;
    setEmployees([]);
    setDepartments([]);
    setDoctorDepartments([]);
    setDoctorProfiles([]);
    setSearchTerm('');
    setShowCreateForm(false);
    setProfileEmployee(null);
    setProfileError(null);
    setFormError(null);
    setFieldErrors({});
    setLoadError(null);
    setPendingAction(null);
  }, [activeHospitalId]);

  const fetchStaffData = useCallback(async () => {
    const reqSeq = ++loadSeqRef.current;
    const reqHospitalId = activeHospitalId;
    if (!reqHospitalId) {
      setEmployees([]);
      setDepartments([]);
      setDoctorDepartments([]);
      setDoctorProfiles([]);
      setLoadError('No active hospital selected. Please select an authorized hospital context to manage staff.');
      setLoading(false);
      return;
    }
    setLoading(true);
    setLoadError(null);
    try {
      const [empList, deptList, doctorDeptList, doctorProfileList] = await Promise.all([
        staffService.listEmployees(reqHospitalId),
        staffService.listDepartments(reqHospitalId),
        staffService.listDoctorDepartments(reqHospitalId),
        staffService.listDoctorProfiles(reqHospitalId),
      ]);
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setEmployees(empList);
      setDepartments(deptList.filter((d) => d.is_active));
      setDoctorDepartments(doctorDeptList.filter((d) => d.is_active));
      setDoctorProfiles(doctorProfileList);
    } catch (err) {
      if (reqSeq !== loadSeqRef.current || activeHospitalIdRef.current !== reqHospitalId) {
        return;
      }
      setLoadError(err instanceof Error ? err.message : 'Failed to load hospital staff.');
    } finally {
      if (reqSeq === loadSeqRef.current && activeHospitalIdRef.current === reqHospitalId) {
        setLoading(false);
      }
    }
  }, [activeHospitalId]);

  useEffect(() => {
    void fetchStaffData();
  }, [fetchStaffData]);

  const filteredEmployees = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return employees;
    return employees.filter((emp) => {
      const fullName = emp.user_details?.full_name?.toLowerCase() ?? '';
      const mail = emp.user_details?.email?.toLowerCase() ?? '';
      const code = emp.employee_id?.toLowerCase() ?? '';
      const dept = emp.department_name?.toLowerCase() ?? '';
      const empRole = emp.role?.toLowerCase() ?? '';
      return (
        fullName.includes(q) ||
        mail.includes(q) ||
        code.includes(q) ||
        dept.includes(q) ||
        empRole.includes(q)
      );
    });
  }, [employees, searchTerm]);

  const resetForm = () => {
    setFirstName('');
    setLastName('');
    setEmail('');
    setPhone('');
    setPassword('');
    setEmployeeId('');
    setDesignation('');
    setRole('doctor');
    setDepartmentId('');
    setAutoApprove(true);
    setFormError(null);
    setFieldErrors({});
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setFieldErrors({});
    setBannerSuccess(null);
    setBannerError(null);

    if (!email.trim() && !phone.trim()) {
      setFormError('Either email or phone number is required.');
      return;
    }
    if (!password || !employeeId.trim() || !designation.trim()) {
      setFormError('Employee ID, designation, and password are required.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await staffService.onboardStaff(
        {
          first_name: firstName.trim(),
          last_name: lastName.trim(),
          email: email.trim() || null,
          phone: phone.trim() || null,
          password,
          employee_id: employeeId.trim(),
          designation: designation.trim(),
          role,
          department: departmentId || null,
          auto_approve: autoApprove,
        },
        activeHospitalId
      );
      setBannerSuccess(res.message);
      resetForm();
      setShowCreateForm(false);
      await fetchStaffData();
    } catch (err) {
      if (err instanceof StaffServiceError) {
        setFormError(err.message);
        if (err.fieldErrors) setFieldErrors(err.fieldErrors);
      } else {
        setFormError('Failed to create staff account.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const openDoctorProfileSetup = (emp: EmployeeItem) => {
    setProfileEmployee(emp);
    setProfileDraft({
      doctorCode: emp.employee_id,
      firstName: emp.user_details?.first_name || '',
      lastName: emp.user_details?.last_name || '',
      gender: '',
      phone: emp.user_details?.phone || '',
      department: '',
    });
    setProfileError(null);
  };

  const handleDoctorProfileCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!profileEmployee || !activeHospitalId) return;
    if (doctorProfiles.some((doctor) => doctor.employee === profileEmployee.id)) {
      setProfileError('This employee already has a Doctor profile. Refresh the staff list.');
      return;
    }
    setCreatingProfile(true);
    setProfileError(null);
    try {
      const payload: CreateDoctorProfilePayload = {
        employee: profileEmployee.id,
        doctor_code: profileDraft.doctorCode.trim(),
        first_name: profileDraft.firstName.trim(),
        last_name: profileDraft.lastName.trim(),
        gender: profileDraft.gender as CreateDoctorProfilePayload['gender'],
        phone: profileDraft.phone.trim(),
        department: profileDraft.department,
      };
      await createDoctorProfileAndRefresh(
        payload,
        (doctorPayload) => staffService.createDoctorProfile(
          doctorPayload as CreateDoctorProfilePayload,
          activeHospitalId
        ),
        fetchStaffData
      );
      setProfileEmployee(null);
      setBannerSuccess(`Doctor profile created for ${profileEmployee.employee_id}.`);
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : 'Failed to create Doctor profile.');
    } finally {
      setCreatingProfile(false);
    }
  };

  const handleApprove = async (emp: EmployeeItem) => {
    setBusyEmployeeId(emp.id);
    setBannerError(null);
    setBannerSuccess(null);
    try {
      const res = await staffService.approveEmployee(emp.id, activeHospitalId);
      setBannerSuccess(res.message);
      await fetchStaffData();
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to approve employee.');
    } finally {
      setBusyEmployeeId(null);
    }
  };

  const handleReject = async (emp: EmployeeItem) => {
    setBusyEmployeeId(emp.id);
    setBannerError(null);
    setBannerSuccess(null);
    try {
      const res = await staffService.rejectEmployee(emp.id, activeHospitalId);
      setBannerSuccess(res.message);
      await fetchStaffData();
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to reject employee.');
    } finally {
      setBusyEmployeeId(null);
    }
  };

  const handleStatusChange = async (emp: EmployeeItem, nextStatus: EmploymentStatus) => {
    if (nextStatus === emp.employment_status) return;
    setBusyEmployeeId(emp.id);
    setBannerError(null);
    setBannerSuccess(null);
    try {
      const res = await staffService.updateEmployeeStatus(
        emp.id,
        { employment_status: nextStatus },
        activeHospitalId
      );
      setBannerSuccess(res.message);
      await fetchStaffData();
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to update employment status.');
    } finally {
      setBusyEmployeeId(null);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Staff Management"
    >
      <div className="flex flex-col gap-4 max-w-[1440px] mx-auto">
        {/* Top Action Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-[#202033] text-[19px] font-bold leading-tight">
              Hospital Staff Directory
            </h2>
            <p className="text-[#77778b] text-[11px]">
              Onboard staff accounts, assign departments &amp; roles, and manage approvals.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="md"
              icon={<RefreshCw className="w-3.5 h-3.5" />}
              onClick={() => void fetchStaffData()}
              disabled={loading}
            >
              Refresh
            </Button>
            <Button
              variant="primary"
              size="md"
              disabled={!activeHospitalId}
              icon={showCreateForm ? <X className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
              onClick={() => {
                setShowCreateForm((prev) => !prev);
                setFormError(null);
                setFieldErrors({});
              }}
            >
              {showCreateForm ? 'Close Form' : 'Create Staff'}
            </Button>
          </div>
        </div>

        {/* Status Banners */}
        {bannerSuccess && (
          <div className="flex items-center gap-2.5 p-3 rounded-[9px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px] font-medium">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{bannerSuccess}</span>
          </div>
        )}
        {bannerError && (
          <div className="flex items-center gap-2.5 p-3 rounded-[9px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px] font-medium">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{bannerError}</span>
          </div>
        )}

        {/* Create Staff Form */}
        {showCreateForm && (
          <form
            onSubmit={handleCreateSubmit}
            className="bg-white border border-[#eae8f1] rounded-[12px] p-5 shadow-sm"
          >
            <h3 className="text-[14px] font-bold text-[#202033] mb-3">
              Onboard New Staff Member
            </h3>

            {formError && (
              <div className="mb-4 flex items-start gap-2 p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{formError}</span>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  First Name
                </label>
                <input
                  type="text"
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                  placeholder="Nusrat"
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Last Name
                </label>
                <input
                  type="text"
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                  placeholder="Jahan"
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Email Address
                </label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="staff@hospital.org"
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
                />
                {fieldErrors.email && (
                  <p className="text-[10px] text-[#d95766] mt-0.5">{fieldErrors.email}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Phone Number
                </label>
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+88017..."
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
                />
                {fieldErrors.phone && (
                  <p className="text-[10px] text-[#d95766] mt-0.5">{fieldErrors.phone}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Password *
                </label>
                <div className="relative">
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Min 8 characters"
                    className="w-full h-[38px] pl-3 pr-9 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#77778b]"
                  >
                    {showPassword ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                  </button>
                </div>
                {fieldErrors.password && (
                  <p className="text-[10px] text-[#d95766] mt-0.5">{fieldErrors.password}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Employee ID *
                </label>
                <input
                  type="text"
                  required
                  value={employeeId}
                  onChange={(e) => setEmployeeId(e.target.value)}
                  placeholder="DOC-002"
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
                />
                {fieldErrors.employee_id && (
                  <p className="text-[10px] text-[#d95766] mt-0.5">{fieldErrors.employee_id}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Designation *
                </label>
                <input
                  type="text"
                  required
                  value={designation}
                  onChange={(e) => setDesignation(e.target.value)}
                  placeholder="Consultant Physician"
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Role *
                </label>
                <select
                  value={role}
                  onChange={(e) => setRole(e.target.value as Exclude<EmployeeRole, 'hospital_admin'>)}
                  className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px] focus:outline-none focus:border-[#6d4aff]"
                >
                  {ONBOARDABLE_ROLES.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </select>
                {fieldErrors.role && (
                  <p className="text-[10px] text-[#d95766] mt-0.5">{fieldErrors.role}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Department
                </label>
                <select
                  value={departmentId}
                  onChange={(e) => setDepartmentId(e.target.value)}
                  className="w-full h-[38px] px-2.5 rounded-[8px] border border-[#dad7e8] bg-white text-[12px] focus:outline-none focus:border-[#6d4aff]"
                >
                  <option value="">— No Department —</option>
                  {departments.map((dept) => (
                    <option key={dept.id} value={dept.id}>
                      {dept.name} ({dept.department_type})
                    </option>
                  ))}
                </select>
                {fieldErrors.department && (
                  <p className="text-[10px] text-[#d95766] mt-0.5">{fieldErrors.department}</p>
                )}
              </div>
            </div>

            <div className="mt-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-[#eae8f1]">
              <label className="inline-flex items-center gap-2 text-[12px] text-[#202033] cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoApprove}
                  onChange={(e) => setAutoApprove(e.target.checked)}
                  className="rounded border-[#dad7e8] text-[#6d4aff] focus:ring-[#6d4aff]"
                />
                <span>Approve staff account immediately</span>
              </label>

              <div className="flex items-center gap-2">
                <Button variant="ghost" onClick={resetForm} disabled={submitting}>
                  Reset
                </Button>
                <Button type="submit" variant="primary" disabled={submitting}>
                  {submitting ? 'Creating Staff...' : 'Create Staff Account'}
                </Button>
              </div>
            </div>
          </form>
        )}

        {/* Search + Table Card */}
        <div className="bg-white border border-[#eae8f1] rounded-[12px] overflow-hidden shadow-sm">
          <div className="p-4 border-b border-[#eae8f1] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="relative w-full sm:max-w-[320px]">
              <Search className="w-3.5 h-3.5 text-[#77778b] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search name, ID, role, department..."
                className="w-full h-[36px] pl-8 pr-3 rounded-[8px] border border-[#dad7e8] text-[12px] focus:outline-none focus:border-[#6d4aff]"
              />
            </div>
            <span className="text-[11px] text-[#77778b] font-medium">
              Showing {filteredEmployees.length} of {employees.length} staff
            </span>
          </div>

          {loading ? (
            <div className="p-8 text-center text-[12px] text-[#77778b]">
              Loading hospital staff...
            </div>
          ) : loadError ? (
            <div className="p-8 text-center text-[12px] text-[#d95766]">
              {loadError}
            </div>
          ) : filteredEmployees.length === 0 ? (
            <div className="p-8 text-center text-[12px] text-[#77778b]">
              No staff records found for this hospital.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-[#f8f7fb] border-b border-[#eae8f1] text-[10px] font-semibold uppercase tracking-wider text-[#77778b]">
                    <th className="py-3 px-4">Staff Member</th>
                    <th className="py-3 px-4">Employee ID</th>
                    <th className="py-3 px-4">Department</th>
                    <th className="py-3 px-4">Role</th>
                    <th className="py-3 px-4">Employment</th>
                    <th className="py-3 px-4">Approval</th>
                    <th className="py-3 px-4">Doctor Profile</th>
                    <th className="py-3 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eae8f1] text-[12px]">
                  {filteredEmployees.map((emp) => {
                    const isSelf = emp.user === user?.id;
                    const isBusy = busyEmployeeId === emp.id;
                    const doctorProfile = doctorProfiles.find((doctor) => doctor.employee === emp.id);
                    const profileRowState = getDoctorProfileRowState(emp, doctorProfile);
                    const doctorDepartmentName = doctorProfile
                      ? doctorDepartments.find((department) => department.id === doctorProfile.department)?.name
                      : undefined;
                    return (
                      <tr key={emp.id} className="hover:bg-[#faf9fd]">
                        <td className="py-3 px-4">
                          <div className="font-semibold text-[#202033]">
                            {emp.user_details?.full_name || emp.employee_id}
                          </div>
                          <div className="text-[10px] text-[#77778b]">
                            {emp.user_details?.email || emp.user_details?.phone || '—'} · {emp.designation}
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono text-[11px] text-[#202033]">
                          {emp.employee_id}
                        </td>
                        <td className="py-3 px-4 text-[#202033]">
                          {emp.department_name || <span className="text-[#a2a0b0]">Unassigned</span>}
                        </td>
                        <td className="py-3 px-4 capitalize text-[#202033]">
                          {emp.role.replace(/_/g, ' ')}
                        </td>
                        <td className="py-3 px-4">
                          <Badge variant={employmentVariant(emp.employment_status)}>
                            {emp.employment_status.replace(/_/g, ' ')}
                          </Badge>
                        </td>
                        <td className="py-3 px-4">
                          <Badge variant={approvalVariant(emp.approval_status)}>
                            {emp.approval_status}
                          </Badge>
                        </td>
                        <td className="py-3 px-4">
                          {profileRowState.kind === 'profile' && doctorProfile ? (
                            <div>
                              <div className="font-medium text-[#202033]">
                                {profileRowState.name} ({profileRowState.doctorCode})
                              </div>
                              <div className="text-[10px] text-[#77778b]">
                                {doctorDepartmentName || 'Doctor department'} · {profileRowState.status.replace(/_/g, ' ')}
                              </div>
                            </div>
                          ) : profileRowState.kind === 'create' ? (
                              <Button size="sm" variant="secondary" disabled={isBusy || creatingProfile}
                                onClick={() => openDoctorProfileSetup(emp)}>
                                Create Doctor Profile
                              </Button>
                          ) : profileRowState.kind === 'ineligible' ? (
                            <span className="text-[10px] text-[#77778b]">
                              Available after Employee approval and activation
                            </span>
                          ) : <span className="text-[#a2a0b0]">—</span>}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <div className="inline-flex items-center gap-1.5 justify-end">
                            {emp.approval_status === 'pending' && !isSelf && (
                              <>
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  icon={<UserCheck className="w-3 h-3" />}
                                  disabled={isBusy}
                                  onClick={() => void handleApprove(emp)}
                                >
                                  Approve
                                </Button>
                                <Button
                                  size="sm"
                                  variant="danger"
                                  icon={<UserX className="w-3 h-3" />}
                                  disabled={isBusy}
                                  onClick={() => setPendingAction({ kind: 'reject', emp })}
                                >
                                  Reject
                                </Button>
                              </>
                            )}
                            {emp.approval_status === 'approved' && (
                              <select
                                aria-label={`Employment status for ${emp.employee_id}`}
                                value={emp.employment_status}
                                disabled={isBusy || isSelf}
                                onChange={(e) => {
                                  const nextStatus = e.target.value as EmploymentStatus;
                                  if (nextStatus === emp.employment_status) return;
                                  if (nextStatus !== 'active') {
                                    setPendingAction({ kind: 'status', emp, nextStatus });
                                  } else {
                                    void handleStatusChange(emp, nextStatus);
                                  }
                                }}
                                className="h-[28px] px-2 rounded-[6px] border border-[#dad7e8] bg-white text-[11px] text-[#202033] focus:outline-none focus:border-[#6d4aff] disabled:opacity-50 disabled:cursor-not-allowed"
                              >
                                {EMPLOYMENT_STATUS_OPTIONS.map((opt) => (
                                  <option key={opt.value} value={opt.value}>
                                    {opt.label}
                                  </option>
                                ))}
                              </select>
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

        {profileEmployee && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
            <form onSubmit={handleDoctorProfileCreate} className="w-full max-w-xl rounded-xl bg-white p-5 shadow-xl">
              <div className="mb-4 flex items-start justify-between gap-3">
                <div>
                  <h3 className="text-[16px] font-bold text-[#202033]">Create Doctor Profile</h3>
                  <p className="text-[11px] text-[#77778b]">Linked to Employee {profileEmployee.employee_id}.</p>
                </div>
                <Button type="button" variant="ghost" disabled={creatingProfile}
                  onClick={() => setProfileEmployee(null)} aria-label="Close Doctor profile form">
                  <X className="h-4 w-4" />
                </Button>
              </div>
              {profileError && (
                <div className="mb-3 rounded-lg border border-[#f8d7da] bg-[#fdf2f3] p-3 text-[12px] text-[#d95766]">
                  {profileError}
                </div>
              )}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="text-[11px] font-semibold text-[#202033]">Doctor code
                  <input required value={profileDraft.doctorCode}
                    onChange={(e) => setProfileDraft({ ...profileDraft, doctorCode: e.target.value })}
                    className="mt-1 h-[38px] w-full rounded-lg border border-[#dad7e8] px-3 text-[12px]" />
                </label>
                <label className="text-[11px] font-semibold text-[#202033]">Doctor department
                  <select required value={profileDraft.department}
                    onChange={(e) => setProfileDraft({ ...profileDraft, department: e.target.value })}
                    className="mt-1 h-[38px] w-full rounded-lg border border-[#dad7e8] bg-white px-3 text-[12px]">
                    <option value="">Select Doctor department...</option>
                    {doctorDepartments.map((department) => (
                      <option key={department.id} value={department.id}>{department.name}</option>
                    ))}
                  </select>
                </label>
                <label className="text-[11px] font-semibold text-[#202033]">First name
                  <input required value={profileDraft.firstName}
                    onChange={(e) => setProfileDraft({ ...profileDraft, firstName: e.target.value })}
                    className="mt-1 h-[38px] w-full rounded-lg border border-[#dad7e8] px-3 text-[12px]" />
                </label>
                <label className="text-[11px] font-semibold text-[#202033]">Last name
                  <input value={profileDraft.lastName}
                    onChange={(e) => setProfileDraft({ ...profileDraft, lastName: e.target.value })}
                    className="mt-1 h-[38px] w-full rounded-lg border border-[#dad7e8] px-3 text-[12px]" />
                </label>
                <label className="text-[11px] font-semibold text-[#202033]">Gender
                  <select required value={profileDraft.gender}
                    onChange={(e) => setProfileDraft({ ...profileDraft, gender: e.target.value })}
                    className="mt-1 h-[38px] w-full rounded-lg border border-[#dad7e8] bg-white px-3 text-[12px]">
                    <option value="">Select gender...</option>
                    <option value="female">Female</option>
                    <option value="male">Male</option>
                    <option value="other">Other</option>
                  </select>
                </label>
                <label className="text-[11px] font-semibold text-[#202033]">Phone
                  <input required type="tel" value={profileDraft.phone}
                    onChange={(e) => setProfileDraft({ ...profileDraft, phone: e.target.value })}
                    className="mt-1 h-[38px] w-full rounded-lg border border-[#dad7e8] px-3 text-[12px]" />
                </label>
              </div>
              <div className="mt-5 flex justify-end gap-2">
                <Button type="button" variant="outline" disabled={creatingProfile}
                  onClick={() => setProfileEmployee(null)}>Cancel</Button>
                <Button type="submit" variant="primary" disabled={creatingProfile || !doctorDepartments.length}>
                  {creatingProfile ? 'Creating Profile...' : 'Create Profile'}
                </Button>
              </div>
              {!doctorDepartments.length && (
                <p className="mt-2 text-right text-[10px] text-[#d95766]">
                  No active Doctor departments are available for this hospital.
                </p>
              )}
            </form>
          </div>
        )}
      </div>
      <ConfirmDialog
        open={Boolean(pendingAction)}
        title={
          pendingAction?.kind === 'reject'
            ? 'Reject Staff Application'
            : 'Change Employment Status'
        }
        description={
          pendingAction?.kind === 'reject'
            ? `Are you sure you want to reject ${pendingAction.emp.user_details?.full_name || pendingAction.emp.employee_id} (${pendingAction.emp.employee_id})? Any linked Doctor profile will be marked inactive.`
            : pendingAction?.kind === 'status'
              ? `Change employment status for ${pendingAction.emp.user_details?.full_name || pendingAction.emp.employee_id} (${pendingAction.emp.employee_id}) to "${pendingAction.nextStatus.replace(/_/g, ' ')}"? Any linked active Doctor profile will be updated to match.`
              : ''
        }
        confirmLabel={pendingAction?.kind === 'reject' ? 'Reject Staff' : 'Confirm Status Change'}
        variant="danger"
        isLoading={Boolean(pendingAction && busyEmployeeId === pendingAction.emp.id)}
        onConfirm={() => {
          if (!pendingAction) return;
          const action = pendingAction;
          setPendingAction(null);
          if (action.kind === 'reject') {
            void handleReject(action.emp);
          } else {
            void handleStatusChange(action.emp, action.nextStatus);
          }
        }}
        onCancel={() => {
          if (!pendingAction || busyEmployeeId !== pendingAction.emp.id) {
            setPendingAction(null);
          }
        }}
      />
    </DashboardLayout>
  );
};
