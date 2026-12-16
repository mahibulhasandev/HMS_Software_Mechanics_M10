import React, { useCallback, useEffect, useState } from 'react';
import { Building2, RefreshCw, Save } from 'lucide-react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { Button } from '../../components/common/Button';
import { HospitalStatusBadge } from '../../components/hospitals/HospitalStatusBadge';
import { useAuth } from '../../context/AuthContext';
import { Hospital } from '../../types';
import {
  HospitalServiceError,
  hospitalService,
  isAbortError,
} from '../../services/hospitalService';
import { HOSPITAL_TIMEZONE_OPTIONS } from '../../services/hospitalMockData';

export const HospitalProfilePage: React.FC = () => {
  const { navItems, sidebarUserProfile, activeHospitalId } = useAuth();
  const [hospital, setHospital] = useState<Hospital | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [success, setSuccess] = useState<string | null>(null);

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [address, setAddress] = useState('');
  const [timezone, setTimezone] = useState('UTC');

  const populateForm = (data: Hospital) => {
    setName(data.name || '');
    setEmail(data.email || '');
    setPhone(data.phone || '');
    setAddress(data.address || '');
    setTimezone(data.timezone || 'UTC');
  };

  const loadProfile = useCallback(
    async (signal?: AbortSignal) => {
      setSuccess(null);
      setFieldErrors({});
      if (!activeHospitalId) {
        setHospital(null);
        setLoading(false);
        setError('No active hospital selected.');
        return;
      }
      setHospital(null);
      setLoading(true);
      setError(null);
      try {
        const data = await hospitalService.getHospitalAdminProfile(activeHospitalId, { signal });
        setHospital(data);
        populateForm(data);
      } catch (err) {
        if (isAbortError(err)) return;
        setHospital(null);
        setError(
          err instanceof HospitalServiceError
            ? err.message
            : 'Unable to load hospital profile.'
        );
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [activeHospitalId]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadProfile(controller.signal);
    return () => controller.abort();
  }, [loadProfile]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    if (!activeHospitalId) {
      setError('No active hospital selected.');
      return;
    }

    const nextFieldErrors: Record<string, string> = {};
    if (!name.trim()) nextFieldErrors.name = 'Hospital name is required.';
    if (!email.trim()) nextFieldErrors.email = 'Email is required.';
    if (!phone.trim()) nextFieldErrors.phone = 'Phone number is required.';
    if (!address.trim()) nextFieldErrors.address = 'Address is required.';
    if (!timezone.trim()) nextFieldErrors.timezone = 'Timezone is required.';

    if (Object.keys(nextFieldErrors).length > 0) {
      setFieldErrors(nextFieldErrors);
      setError('Please fix the highlighted fields before saving.');
      return;
    }

    setSaving(true);
    setError(null);
    setFieldErrors({});
    setSuccess(null);

    try {
      const res = await hospitalService.updateHospitalAdminProfile(activeHospitalId, {
        name,
        email,
        phone,
        address,
        timezone,
      });
      setHospital(res.hospital);
      populateForm(res.hospital);
      setSuccess(res.message || 'Hospital profile updated successfully.');
    } catch (err) {
      if (err instanceof HospitalServiceError) {
        setError(err.message);
        if (err.fieldErrors) {
          setFieldErrors(err.fieldErrors as Record<string, string>);
        }
      } else {
        setError('Unable to update hospital profile.');
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={navItems.workspaceNav}
      managementNav={navItems.managementNav}
      userProfile={sidebarUserProfile}
      pageTitle="Hospital Profile"
    >
      <div className="flex flex-col gap-5 max-w-[1040px] mx-auto">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-[19px] font-bold text-[#202033]">Hospital Profile &amp; Configuration</h2>
            <p className="text-[11px] text-[#77778b]">
              Manage contact, address, and timezone settings for your active hospital.
            </p>
          </div>
          <Button
            variant="outline"
            icon={<RefreshCw className="w-3.5 h-3.5" />}
            onClick={() => void loadProfile()}
            disabled={loading}
          >
            Refresh
          </Button>
        </div>

        {success && (
          <div className="p-3 rounded-[8px] bg-[#eefaf6] border border-[#cdeee3] text-[#159b72] text-[12px]">
            {success}
          </div>
        )}
        {error && (
          <div className="p-3 rounded-[8px] bg-[#fdf2f3] border border-[#f8d7da] text-[#d95766] text-[12px]">
            {error}
          </div>
        )}

        {loading ? (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-8 text-center text-[12px] text-[#77778b]">
            Loading hospital profile...
          </div>
        ) : hospital ? (
          <form
            onSubmit={handleSubmit}
            className="bg-white border border-[#eae8f1] rounded-[12px] p-5 flex flex-col gap-5 shadow-sm"
          >
            {/* Read-only Tenant Identity */}
            <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#eae8f1]">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-[10px] bg-[#eee9ff] text-[#6d4aff] flex items-center justify-center">
                  <Building2 className="w-5 h-5" />
                </div>
                <div>
                  <p className="text-[11px] text-[#77778b]">Registration Number (Read-Only)</p>
                  <p className="text-[13px] font-mono font-semibold text-[#202033]">
                    {hospital.registration_number || 'Not Assigned'}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[11px] text-[#77778b]">Status:</span>
                <HospitalStatusBadge status={hospital.status} />
              </div>
            </div>

            {/* Editable Fields */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Hospital Name *
                </label>
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                />
                {fieldErrors.name && (
                  <p className="text-[11px] text-[#d95766] mt-1">{fieldErrors.name}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Timezone *
                </label>
                <select
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] bg-white text-[12px]"
                >
                  {!HOSPITAL_TIMEZONE_OPTIONS.includes(timezone) && (
                    <option value={timezone}>{timezone}</option>
                  )}
                  {HOSPITAL_TIMEZONE_OPTIONS.map((tz) => (
                    <option key={tz} value={tz}>
                      {tz}
                    </option>
                  ))}
                </select>
                {fieldErrors.timezone && (
                  <p className="text-[11px] text-[#d95766] mt-1">{fieldErrors.timezone}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Email *
                </label>
                <input
                  required
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                />
                {fieldErrors.email && (
                  <p className="text-[11px] text-[#d95766] mt-1">{fieldErrors.email}</p>
                )}
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Phone *
                </label>
                <input
                  required
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="w-full h-[38px] px-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                />
                {fieldErrors.phone && (
                  <p className="text-[11px] text-[#d95766] mt-1">{fieldErrors.phone}</p>
                )}
              </div>

              <div className="sm:col-span-2">
                <label className="block text-[11px] font-semibold text-[#202033] mb-1">
                  Address *
                </label>
                <textarea
                  required
                  rows={3}
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  className="w-full p-3 rounded-[8px] border border-[#dad7e8] text-[12px]"
                />
                {fieldErrors.address && (
                  <p className="text-[11px] text-[#d95766] mt-1">{fieldErrors.address}</p>
                )}
              </div>
            </div>

            <div className="flex items-center justify-between pt-2 border-t border-[#eae8f1]">
              <p className="text-[11px] text-[#77778b]">
                Last updated: {new Date(hospital.updated_at).toLocaleString()}
              </p>
              <Button type="submit" disabled={saving} icon={<Save className="w-3.5 h-3.5" />}>
                {saving ? 'Saving...' : 'Save Changes'}
              </Button>
            </div>
          </form>
        ) : null}
      </div>
    </DashboardLayout>
  );
};
