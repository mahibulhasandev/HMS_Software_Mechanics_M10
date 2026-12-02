import React, { useId, useRef, useState } from 'react';
import { AlertCircle, Lock } from 'lucide-react';
import {
  Hospital,
  HospitalCreatePayload,
  HospitalProfileUpdatePayload,
  HospitalStatus,
} from '../../types';
import {
  HOSPITAL_STATUS_OPTIONS,
  HOSPITAL_TIMEZONE_OPTIONS,
} from '../../services/hospitalMockData';
import { Button } from '../common/Button';
import { HospitalStatusBadge } from './HospitalStatusBadge';

type HospitalFormValues = {
  registration_number: string;
  name: string;
  address: string;
  phone: string;
  email: string;
  status: HospitalStatus;
  timezone: string;
};

type FormErrors = Partial<Record<keyof HospitalFormValues, string>>;

interface HospitalFormCreateProps {
  mode: 'create';
  initialHospital?: never;
  isSubmitting?: boolean;
  serverError?: string | null;
  serverFieldErrors?: Partial<Record<string, string>>;
  onSubmit: (payload: HospitalCreatePayload) => Promise<void> | void;
  onCancel: () => void;
}

interface HospitalFormEditProfileProps {
  mode: 'edit-profile';
  initialHospital: Hospital;
  isSubmitting?: boolean;
  serverError?: string | null;
  serverFieldErrors?: Partial<Record<string, string>>;
  onSubmit: (payload: HospitalProfileUpdatePayload) => Promise<void> | void;
  onCancel: () => void;
}

type HospitalFormProps = HospitalFormCreateProps | HospitalFormEditProfileProps;

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE_REGEX = /^\+?[0-9\s\-()]{7,20}$/;

function validateField(
  field: keyof HospitalFormValues,
  value: string,
  _mode: 'create' | 'edit-profile'
): string | undefined {
  const trimmed = value.trim();

  switch (field) {
    case 'name':
      if (!trimmed) return 'Hospital name is required.';
      if (trimmed.length > 255) return 'Hospital name must be 255 characters or fewer.';
      return undefined;
    case 'registration_number':
      if (trimmed.length > 100) {
        return 'Registration number must be 100 characters or fewer.';
      }
      return undefined;
    case 'email':
      if (!trimmed) return 'Contact email is required.';
      if (!EMAIL_REGEX.test(trimmed)) {
        return 'Enter a valid email address (e.g. admin@hospital.org).';
      }
      return undefined;
    case 'phone':
      if (!trimmed) return 'Contact phone number is required.';
      if (trimmed.length > 20) return 'Phone number must be 20 characters or fewer.';
      if (!PHONE_REGEX.test(trimmed)) {
        return 'Enter a valid phone number (7–20 digits, optional + prefix).';
      }
      return undefined;
    case 'address':
      if (!trimmed) return 'Hospital address is required.';
      return undefined;
    case 'timezone':
      if (!trimmed) return 'Timezone is required.';
      if (trimmed.length > 50) return 'Timezone must be 50 characters or fewer.';
      return undefined;
    case 'status':
      if (!['active', 'inactive', 'suspended'].includes(trimmed)) {
        return 'Select a valid hospital status.';
      }
      return undefined;
    default:
      return undefined;
  }
}

export const HospitalForm: React.FC<HospitalFormProps> = (props) => {
  const {
    mode,
    isSubmitting = false,
    serverError,
    serverFieldErrors,
    onCancel,
  } = props;

  const initial = mode === 'edit-profile' ? props.initialHospital : undefined;

  const [values, setValues] = useState<HospitalFormValues>({
    registration_number: initial?.registration_number ?? '',
    name: initial?.name ?? '',
    address: initial?.address ?? '',
    phone: initial?.phone ?? '',
    email: initial?.email ?? '',
    status: initial?.status ?? 'active',
    timezone: initial?.timezone ?? 'Asia/Dhaka',
  });

  const [touched, setTouched] = useState<Partial<Record<keyof HospitalFormValues, boolean>>>({});
  const [errors, setErrors] = useState<FormErrors>({});

  const formRef = useRef<HTMLFormElement>(null);
  const baseId = useId();

  const mergedErrors: FormErrors = {
    ...errors,
    ...(serverFieldErrors as FormErrors),
  };

  const handleChange = (field: keyof HospitalFormValues, nextValue: string) => {
    setValues((prev) => ({ ...prev, [field]: nextValue }));
    // Clear existing error immediately once user edits and value becomes valid
    if (touched[field] || errors[field]) {
      const nextErr = validateField(field, nextValue, mode);
      setErrors((prev) => ({ ...prev, [field]: nextErr }));
    }
  };

  const handleBlur = (field: keyof HospitalFormValues) => {
    setTouched((prev) => ({ ...prev, [field]: true }));
    const err = validateField(field, values[field], mode);
    setErrors((prev) => ({ ...prev, [field]: err }));
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();

    const fieldsToValidate: (keyof HospitalFormValues)[] =
      mode === 'create'
        ? ['name', 'registration_number', 'email', 'phone', 'address', 'status', 'timezone']
        : ['name', 'email', 'phone', 'address', 'timezone'];

    const nextErrors: FormErrors = {};
    const nextTouched: Partial<Record<keyof HospitalFormValues, boolean>> = {};

    for (const field of fieldsToValidate) {
      nextTouched[field] = true;
      const err = validateField(field, values[field], mode);
      if (err) nextErrors[field] = err;
    }

    setTouched((prev) => ({ ...prev, ...nextTouched }));
    setErrors(nextErrors);

    const firstInvalidField = fieldsToValidate.find((f) => Boolean(nextErrors[f]));
    if (firstInvalidField) {
      const el = formRef.current?.querySelector<HTMLElement>(`[name="${firstInvalidField}"]`);
      el?.focus();
      return;
    }

    if (mode === 'create') {
      await props.onSubmit({
        name: values.name.trim(),
        registration_number: values.registration_number.trim() || null,
        address: values.address.trim(),
        phone: values.phone.trim(),
        email: values.email.trim(),
        status: values.status,
        timezone: values.timezone.trim() || 'Asia/Dhaka',
      });
    } else {
      // Strictly send ONLY editable fields defined by HospitalProfileSerializer
      await props.onSubmit({
        name: values.name.trim(),
        address: values.address.trim(),
        phone: values.phone.trim(),
        email: values.email.trim(),
        timezone: values.timezone.trim(),
      });
    }
  };

  const inputBaseClass = (hasError: boolean) =>
    `w-full rounded-[8px] border px-3 py-2.5 text-[12px] text-[#202033] bg-white transition-colors focus:outline-none focus:ring-2 ${
      hasError
        ? 'border-[#d95766] bg-[#fdf2f3]/40 focus:ring-[#d95766]/30'
        : 'border-[#eae8f1] focus:border-[#6d4aff] focus:ring-[#6d4aff]/20'
    }`;

  return (
    <form ref={formRef} onSubmit={handleSubmit} noValidate className="flex flex-col gap-5">
      {serverError && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-[8px] border border-[#f8d7da] bg-[#fdf2f3] px-3.5 py-3 text-[12px] text-[#d95766]"
        >
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
          <span>{serverError}</span>
        </div>
      )}

      {/* Protected Read-Only Fields Section (Edit Profile Mode Only) */}
      {mode === 'edit-profile' && initial && (
        <div className="rounded-[10px] border border-[#eae8f1] bg-[#f8f7fb] p-4">
          <div className="flex items-center gap-2 text-[11px] font-semibold text-[#77778b] mb-3">
            <Lock className="w-3.5 h-3.5 text-[#6d4aff]" aria-hidden="true" />
            <span>Protected Tenant Fields (Read-Only)</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-[11px]">
            <div>
              <span className="block text-[#77778b] text-[10px] mb-0.5">Hospital ID</span>
              <span className="font-mono text-[10px] text-[#202033] break-all">{initial.id}</span>
            </div>
            <div>
              <span className="block text-[#77778b] text-[10px] mb-0.5">Registration Number</span>
              <span className="font-medium text-[#202033]">
                {initial.registration_number || 'Not Assigned'}
              </span>
            </div>
            <div>
              <span className="block text-[#77778b] text-[10px] mb-0.5">Current Status</span>
              <HospitalStatusBadge status={initial.status} />
            </div>
            <div>
              <span className="block text-[#77778b] text-[10px] mb-0.5">Created Date</span>
              <span className="font-medium text-[#202033]">
                {new Date(initial.created_at).toLocaleDateString()}
              </span>
            </div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Hospital Name */}
        <div className="flex flex-col gap-1.5 md:col-span-2">
          <label htmlFor={`${baseId}-name`} className="text-[11px] font-semibold text-[#202033]">
            Hospital Name <span className="text-[#d95766]" aria-hidden="true">*</span>
          </label>
          <input
            id={`${baseId}-name`}
            name="name"
            type="text"
            required
            maxLength={255}
            value={values.name}
            onChange={(e) => handleChange('name', e.target.value)}
            onBlur={() => handleBlur('name')}
            aria-invalid={mergedErrors.name ? 'true' : 'false'}
            aria-describedby={mergedErrors.name ? `${baseId}-name-err` : undefined}
            placeholder="e.g. Green Life Hospital & Research Center"
            className={inputBaseClass(Boolean(mergedErrors.name))}
          />
          {mergedErrors.name && (
            <p id={`${baseId}-name-err`} className="text-[11px] text-[#d95766] flex items-center gap-1">
              <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
              <span>{mergedErrors.name}</span>
            </p>
          )}
        </div>

        {/* Registration Number (Editable ONLY on Create) */}
        {mode === 'create' && (
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${baseId}-reg`} className="text-[11px] font-semibold text-[#202033]">
              Registration Number
            </label>
            <input
              id={`${baseId}-reg`}
              name="registration_number"
              type="text"
              maxLength={100}
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
              value={values.registration_number}
              onChange={(e) => handleChange('registration_number', e.target.value)}
              onBlur={() => handleBlur('registration_number')}
              aria-invalid={mergedErrors.registration_number ? 'true' : 'false'}
              aria-describedby={
                mergedErrors.registration_number
                  ? `${baseId}-reg-hint ${baseId}-reg-err`
                  : `${baseId}-reg-hint`
              }
              placeholder="e.g. REG-BD-2026-011"
              className={inputBaseClass(Boolean(mergedErrors.registration_number))}
            />
            <span id={`${baseId}-reg-hint`} className="text-[10px] text-[#77778b]">
              Optional. Must be unique across all hospitals if provided.
            </span>
            {mergedErrors.registration_number && (
              <p id={`${baseId}-reg-err`} className="text-[11px] text-[#d95766] flex items-center gap-1">
                <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
                <span>{mergedErrors.registration_number}</span>
              </p>
            )}
          </div>
        )}

        {/* Status (Editable ONLY on Create; changes after creation go through Activate/Suspend actions) */}
        {mode === 'create' && (
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${baseId}-status`} className="text-[11px] font-semibold text-[#202033]">
              Initial Status <span className="text-[#d95766]" aria-hidden="true">*</span>
            </label>
            <select
              id={`${baseId}-status`}
              name="status"
              required
              value={values.status}
              onChange={(e) => handleChange('status', e.target.value as HospitalStatus)}
              onBlur={() => handleBlur('status')}
              aria-invalid={mergedErrors.status ? 'true' : 'false'}
              aria-describedby={mergedErrors.status ? `${baseId}-status-err` : undefined}
              className={inputBaseClass(Boolean(mergedErrors.status))}
            >
              {HOSPITAL_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            {mergedErrors.status && (
              <p id={`${baseId}-status-err`} className="text-[11px] text-[#d95766] flex items-center gap-1">
                <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
                <span>{mergedErrors.status}</span>
              </p>
            )}
          </div>
        )}

        {/* Contact Email */}
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${baseId}-email`} className="text-[11px] font-semibold text-[#202033]">
            Contact Email <span className="text-[#d95766]" aria-hidden="true">*</span>
          </label>
          <input
            id={`${baseId}-email`}
            name="email"
            type="email"
            required
            autoComplete="email"
            autoCorrect="off"
            autoCapitalize="none"
            spellCheck={false}
            value={values.email}
            onChange={(e) => handleChange('email', e.target.value)}
            onBlur={() => handleBlur('email')}
            aria-invalid={mergedErrors.email ? 'true' : 'false'}
            aria-describedby={mergedErrors.email ? `${baseId}-email-err` : undefined}
            placeholder="admin@hospital.org"
            className={inputBaseClass(Boolean(mergedErrors.email))}
          />
          {mergedErrors.email && (
            <p id={`${baseId}-email-err`} className="text-[11px] text-[#d95766] flex items-center gap-1">
              <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
              <span>{mergedErrors.email}</span>
            </p>
          )}
        </div>

        {/* Contact Phone */}
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${baseId}-phone`} className="text-[11px] font-semibold text-[#202033]">
            Phone Number <span className="text-[#d95766]" aria-hidden="true">*</span>
          </label>
          <input
            id={`${baseId}-phone`}
            name="phone"
            type="tel"
            required
            maxLength={20}
            autoComplete="tel"
            value={values.phone}
            onChange={(e) => handleChange('phone', e.target.value)}
            onBlur={() => handleBlur('phone')}
            aria-invalid={mergedErrors.phone ? 'true' : 'false'}
            aria-describedby={mergedErrors.phone ? `${baseId}-phone-err` : undefined}
            placeholder="+8801711000101"
            className={inputBaseClass(Boolean(mergedErrors.phone))}
          />
          {mergedErrors.phone && (
            <p id={`${baseId}-phone-err`} className="text-[11px] text-[#d95766] flex items-center gap-1">
              <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
              <span>{mergedErrors.phone}</span>
            </p>
          )}
        </div>

        {/* Timezone */}
        <div className="flex flex-col gap-1.5 md:col-span-2">
          <label htmlFor={`${baseId}-timezone`} className="text-[11px] font-semibold text-[#202033]">
            Timezone <span className="text-[#d95766]" aria-hidden="true">*</span>
          </label>
          <select
            id={`${baseId}-timezone`}
            name="timezone"
            required
            value={values.timezone}
            onChange={(e) => handleChange('timezone', e.target.value)}
            onBlur={() => handleBlur('timezone')}
            aria-invalid={mergedErrors.timezone ? 'true' : 'false'}
            aria-describedby={mergedErrors.timezone ? `${baseId}-tz-err` : undefined}
            className={inputBaseClass(Boolean(mergedErrors.timezone))}
          >
            {HOSPITAL_TIMEZONE_OPTIONS.map((tz) => (
              <option key={tz} value={tz}>
                {tz}
              </option>
            ))}
          </select>
          {mergedErrors.timezone && (
            <p id={`${baseId}-tz-err`} className="text-[11px] text-[#d95766] flex items-center gap-1">
              <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
              <span>{mergedErrors.timezone}</span>
            </p>
          )}
        </div>

        {/* Address */}
        <div className="flex flex-col gap-1.5 md:col-span-2">
          <label htmlFor={`${baseId}-address`} className="text-[11px] font-semibold text-[#202033]">
            Address <span className="text-[#d95766]" aria-hidden="true">*</span>
          </label>
          <textarea
            id={`${baseId}-address`}
            name="address"
            required
            rows={3}
            autoComplete="street-address"
            value={values.address}
            onChange={(e) => handleChange('address', e.target.value)}
            onBlur={() => handleBlur('address')}
            aria-invalid={mergedErrors.address ? 'true' : 'false'}
            aria-describedby={mergedErrors.address ? `${baseId}-addr-err` : undefined}
            placeholder="Street address, city, postal code"
            className={inputBaseClass(Boolean(mergedErrors.address))}
          />
          {mergedErrors.address && (
            <p id={`${baseId}-addr-err`} className="text-[11px] text-[#d95766] flex items-center gap-1">
              <AlertCircle className="w-3 h-3 shrink-0" aria-hidden="true" />
              <span>{mergedErrors.address}</span>
            </p>
          )}
        </div>
      </div>

      <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#eae8f1]">
        <Button variant="outline" size="md" onClick={onCancel} disabled={isSubmitting}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" size="md" disabled={isSubmitting}>
          {isSubmitting
            ? mode === 'create'
              ? 'Registering...'
              : 'Saving...'
            : mode === 'create'
            ? 'Register Hospital'
            : 'Save Profile Changes'}
        </Button>
      </div>
    </form>
  );
};
