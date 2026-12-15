import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Globe,
  Hash,
  Mail,
  MapPin,
  PauseCircle,
  Pencil,
  Phone,
  ShieldPlus,
} from 'lucide-react';
import { DashboardLayout } from '../../../components/layout/DashboardLayout';
import { Button } from '../../../components/common/Button';
import { ConfirmDialog } from '../../../components/common/ConfirmDialog';
import { HospitalStatusBadge } from '../../../components/hospitals/HospitalStatusBadge';
import { DemoModeBadge } from '../../../components/hospitals/DemoModeBadge';
import { Hospital } from '../../../types';
import {
  platformManagementNav,
  platformUserProfile,
  platformWorkspaceNav,
} from '../../../services/mockData';
import { HospitalServiceError, hospitalService, isAbortError } from '../../../services/hospitalService';

export const HospitalDetailsPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const [hospital, setHospital] = useState<Hospital | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [confirmAction, setConfirmAction] = useState<'activate' | 'suspend' | null>(null);
  const [actionLoading, setActionLoading] = useState(false);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Assign Initial Hospital Admin state
  const [adminFirstName, setAdminFirstName] = useState('');
  const [adminLastName, setAdminLastName] = useState('');
  const [adminEmail, setAdminEmail] = useState('');
  const [adminPhone, setAdminPhone] = useState('');
  const [adminPassword, setAdminPassword] = useState('');
  const [adminEmployeeId, setAdminEmployeeId] = useState('');
  const [adminDesignation, setAdminDesignation] = useState('Hospital Administrator');
  const [assignLoading, setAssignLoading] = useState(false);
  const [assignError, setAssignError] = useState<string | null>(null);
  const [assignSuccess, setAssignSuccess] = useState<string | null>(null);

  const loadHospital = useCallback(async (signal?: AbortSignal) => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const data = await hospitalService.getHospital(id, { signal });
      setHospital(data);
    } catch (err) {
      if (isAbortError(err)) return;
      const msg =
        err instanceof HospitalServiceError
          ? err.message
          : 'Unable to load hospital details.';
      setError(msg);
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, [id]);

  useEffect(() => {
    const controller = new AbortController();
    loadHospital(controller.signal);
    return () => controller.abort();
  }, [loadHospital]);

  const handleConfirmStatusChange = async () => {
    if (!hospital || !confirmAction) return;
    setActionLoading(true);
    try {
      const result =
        confirmAction === 'activate'
          ? await hospitalService.activateHospital(hospital.id)
          : await hospitalService.suspendHospital(hospital.id);
      setHospital(result.hospital);
      setToast({ type: 'success', text: result.message });
      setConfirmAction(null);
    } catch (err) {
      const msg =
        err instanceof HospitalServiceError
          ? err.message
          : 'Unable to update hospital status.';
      setToast({ type: 'error', text: msg });
      setConfirmAction(null);
    } finally {
      setActionLoading(false);
    }
  };

  const handleAssignInitialAdmin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!hospital) return;
    setAssignError(null);
    setAssignSuccess(null);

    if (!adminEmail.trim() && !adminPhone.trim()) {
      setAssignError('Either email or phone number is required.');
      return;
    }

    setAssignLoading(true);
    try {
      const res = await hospitalService.assignInitialAdmin(hospital.id, {
        first_name: adminFirstName.trim(),
        last_name: adminLastName.trim(),
        email: adminEmail.trim() || null,
        phone: adminPhone.trim() || null,
        password: adminPassword,
        employee_id: adminEmployeeId.trim(),
        designation: adminDesignation.trim() || 'Hospital Administrator',
      });
      setAssignSuccess(
        `${res.message} (${res.employee.employee_id})`
      );
      setToast({ type: 'success', text: res.message });
      setAdminFirstName('');
      setAdminLastName('');
      setAdminEmail('');
      setAdminPhone('');
      setAdminPassword('');
      setAdminEmployeeId('');
    } catch (err) {
      const msg =
        err instanceof HospitalServiceError
          ? err.message
          : 'Unable to assign initial Hospital Admin.';
      setAssignError(msg);
      setToast({ type: 'error', text: msg });
    } finally {
      setAssignLoading(false);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={platformWorkspaceNav}
      managementNav={platformManagementNav}
      userProfile={platformUserProfile}
      pageTitle="Hospital Details"
    >
      <div className="flex flex-col gap-4 md:gap-5 max-w-[1040px] mx-auto">
        <div>
          <Button
            variant="ghost"
            size="sm"
            icon={<ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />}
            onClick={() => navigate('/platform/hospitals')}
          >
            Back to Hospitals
          </Button>
        </div>

        {loading && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-6 flex flex-col gap-4" aria-busy="true">
            <div className="h-7 w-1/3 rounded bg-[#f8f7fb] animate-pulse" />
            <div className="h-4 w-1/4 rounded bg-[#f8f7fb] animate-pulse" />
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-2">
              <div className="h-24 rounded bg-[#f8f7fb] animate-pulse" />
              <div className="h-24 rounded bg-[#f8f7fb] animate-pulse" />
            </div>
          </div>
        )}

        {!loading && error && (
          <div
            role="alert"
            className="bg-white border border-[#eae8f1] rounded-[12px] p-8 flex flex-col items-center justify-center text-center gap-3"
          >
            <div className="w-10 h-10 rounded-full bg-[#fdf2f3] text-[#d95766] flex items-center justify-center">
              <AlertCircle className="w-5 h-5" aria-hidden="true" />
            </div>
            <p className="text-[14px] font-semibold text-[#202033]">Hospital Unavailable</p>
            <p className="text-[12px] text-[#77778b]">{error}</p>
            <Button variant="outline" size="sm" onClick={() => navigate('/platform/hospitals')}>
              Return to Directory
            </Button>
          </div>
        )}

        {!loading && !error && hospital && (
          <>
            {/* Summary Header Card */}
            <div className="bg-white border border-[#eae8f1] rounded-[12px] p-5 md:p-6 flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="flex flex-col gap-2">
                <div className="flex items-center gap-2.5 flex-wrap">
                  <h2 className="text-[#202033] text-[20px] font-bold leading-tight">
                    {hospital.name}
                  </h2>
                  <HospitalStatusBadge status={hospital.status} />
                  <DemoModeBadge />
                </div>
                <p className="text-[11px] text-[#77778b] font-mono">
                  ID: {hospital.id}
                </p>
              </div>

              <div className="flex items-center gap-2 flex-wrap">
                <Button
                  variant="outline"
                  size="md"
                  icon={<Pencil className="w-3.5 h-3.5" aria-hidden="true" />}
                  onClick={() => navigate(`/platform/hospitals/${hospital.id}/edit`)}
                >
                  Edit Profile
                </Button>

                {hospital.status !== 'active' && (
                  <Button
                    variant="secondary"
                    size="md"
                    icon={<CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />}
                    onClick={() => setConfirmAction('activate')}
                  >
                    Activate
                  </Button>
                )}

                {hospital.status !== 'suspended' && (
                  <Button
                    variant="danger"
                    size="md"
                    icon={<PauseCircle className="w-3.5 h-3.5" aria-hidden="true" />}
                    onClick={() => setConfirmAction('suspend')}
                  >
                    Suspend
                  </Button>
                )}
              </div>
            </div>

            {/* Details Grid */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {/* Registration & Status Card */}
              <div className="bg-white border border-[#eae8f1] rounded-[12px] p-5 flex flex-col gap-4">
                <h3 className="text-[13px] font-semibold text-[#202033] border-b border-[#eae8f1] pb-2.5">
                  Hospital Information
                </h3>

                <dl className="flex flex-col gap-3.5 text-[12px]">
                  <div className="flex items-start gap-3">
                    <Hash className="w-4 h-4 text-[#6d4aff] shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <dt className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider">
                        Registration Number
                      </dt>
                      <dd className="text-[#202033] font-medium mt-0.5 font-mono">
                        {hospital.registration_number || 'Not Assigned'}
                      </dd>
                    </div>
                  </div>

                  <div className="flex items-start gap-3">
                    <Globe className="w-4 h-4 text-[#6d4aff] shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <dt className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider">
                        Timezone
                      </dt>
                      <dd className="text-[#202033] font-medium mt-0.5">{hospital.timezone}</dd>
                    </div>
                  </div>

                  <div className="flex items-start gap-3">
                    <Calendar className="w-4 h-4 text-[#6d4aff] shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <dt className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider">
                        Created Date
                      </dt>
                      <dd className="text-[#202033] font-medium mt-0.5">
                        {new Date(hospital.created_at).toLocaleString()}
                      </dd>
                    </div>
                  </div>

                  <div className="flex items-start gap-3">
                    <Calendar className="w-4 h-4 text-[#a2a0b0] shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <dt className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider">
                        Last Updated
                      </dt>
                      <dd className="text-[#77778b] mt-0.5">
                        {new Date(hospital.updated_at).toLocaleString()}
                      </dd>
                    </div>
                  </div>
                </dl>
              </div>

              {/* Contact Information Card */}
              <div className="bg-white border border-[#eae8f1] rounded-[12px] p-5 flex flex-col gap-4">
                <h3 className="text-[13px] font-semibold text-[#202033] border-b border-[#eae8f1] pb-2.5">
                  Contact Information
                </h3>

                <dl className="flex flex-col gap-3.5 text-[12px]">
                  <div className="flex items-start gap-3">
                    <Mail className="w-4 h-4 text-[#6d4aff] shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <dt className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider">
                        Email
                      </dt>
                      <dd className="text-[#202033] font-medium mt-0.5">{hospital.email}</dd>
                    </div>
                  </div>

                  <div className="flex items-start gap-3">
                    <Phone className="w-4 h-4 text-[#6d4aff] shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <dt className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider">
                        Phone
                      </dt>
                      <dd className="text-[#202033] font-medium mt-0.5">{hospital.phone}</dd>
                    </div>
                  </div>

                  <div className="flex items-start gap-3">
                    <MapPin className="w-4 h-4 text-[#6d4aff] shrink-0 mt-0.5" aria-hidden="true" />
                    <div>
                      <dt className="text-[10px] font-semibold text-[#77778b] uppercase tracking-wider">
                        Address
                      </dt>
                      <dd className="text-[#202033] mt-0.5 whitespace-pre-line leading-relaxed">
                        {hospital.address}
                      </dd>
                    </div>
                  </div>
                </dl>
              </div>
            </div>

            {/* Assign Initial Hospital Admin */}
            <form
              onSubmit={handleAssignInitialAdmin}
              className="bg-white border border-[#eae8f1] rounded-[12px] p-5 flex flex-col gap-4"
            >
              <div className="flex items-center justify-between border-b border-[#eae8f1] pb-2.5">
                <div className="flex items-center gap-2">
                  <ShieldPlus className="w-4 h-4 text-[#6d4aff]" aria-hidden="true" />
                  <h3 className="text-[13px] font-semibold text-[#202033]">
                    Assign Initial Hospital Admin
                  </h3>
                </div>
                <span className="text-[11px] text-[#77778b]">
                  Provisions the first Hospital Admin account for this hospital
                </span>
              </div>

              {assignSuccess && (
                <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">
                  {assignSuccess}
                </div>
              )}
              {assignError && (
                <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">
                  {assignError}
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-[10px] font-semibold text-[#77778b] mb-1">
                    First Name *
                  </label>
                  <input
                    required
                    value={adminFirstName}
                    onChange={(e) => setAdminFirstName(e.target.value)}
                    placeholder="First name"
                    className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-[#77778b] mb-1">
                    Last Name
                  </label>
                  <input
                    value={adminLastName}
                    onChange={(e) => setAdminLastName(e.target.value)}
                    placeholder="Last name"
                    className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-[#77778b] mb-1">
                    Employee ID *
                  </label>
                  <input
                    required
                    value={adminEmployeeId}
                    onChange={(e) => setAdminEmployeeId(e.target.value)}
                    placeholder="e.g. ADM-001"
                    className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-[#77778b] mb-1">
                    Email (or Phone)
                  </label>
                  <input
                    type="email"
                    value={adminEmail}
                    onChange={(e) => setAdminEmail(e.target.value)}
                    placeholder="admin@hospital.org"
                    className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-[#77778b] mb-1">
                    Phone (or Email)
                  </label>
                  <input
                    value={adminPhone}
                    onChange={(e) => setAdminPhone(e.target.value)}
                    placeholder="+8801700000000"
                    className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold text-[#77778b] mb-1">
                    Password *
                  </label>
                  <input
                    required
                    type="password"
                    value={adminPassword}
                    onChange={(e) => setAdminPassword(e.target.value)}
                    placeholder="Strong password"
                    className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-end justify-between gap-3">
                <div className="w-full sm:w-72">
                  <label className="block text-[10px] font-semibold text-[#77778b] mb-1">
                    Designation
                  </label>
                  <input
                    value={adminDesignation}
                    onChange={(e) => setAdminDesignation(e.target.value)}
                    placeholder="Hospital Administrator"
                    className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                  />
                </div>
                <Button type="submit" disabled={assignLoading}>
                  {assignLoading ? 'Assigning Admin...' : 'Assign Hospital Admin'}
                </Button>
              </div>
            </form>
          </>
        )}
      </div>

      {/* Status Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(confirmAction && hospital)}
        title={confirmAction === 'activate' ? 'Activate Hospital?' : 'Suspend Hospital?'}
        description={
          confirmAction === 'activate'
            ? `Are you sure you want to activate "${hospital?.name}"? Its status will transition to Active.`
            : `Are you sure you want to suspend "${hospital?.name}"? Its status will transition to Suspended.`
        }
        confirmLabel={confirmAction === 'activate' ? 'Activate Hospital' : 'Suspend Hospital'}
        variant={confirmAction === 'suspend' ? 'danger' : 'primary'}
        isLoading={actionLoading}
        onConfirm={handleConfirmStatusChange}
        onCancel={() => setConfirmAction(null)}
      />

      {toast && (
        <div
          role="status"
          aria-live="polite"
          className={`fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-[8px] shadow-lg text-[12px] flex items-center gap-3 ${
            toast.type === 'error'
              ? 'bg-[#d95766] text-white'
              : 'bg-[#202033] text-white'
          }`}
        >
          <span>{toast.text}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            className="opacity-80 hover:opacity-100"
            aria-label="Dismiss notification"
          >
            ✕
          </button>
        </div>
      )}
    </DashboardLayout>
  );
};
