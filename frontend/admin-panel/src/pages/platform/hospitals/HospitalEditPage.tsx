import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { AlertCircle, ArrowLeft } from 'lucide-react';
import { DashboardLayout } from '../../../components/layout/DashboardLayout';
import { Button } from '../../../components/common/Button';
import { HospitalForm } from '../../../components/hospitals/HospitalForm';
import { DemoModeBadge } from '../../../components/hospitals/DemoModeBadge';
import { Hospital, HospitalProfileUpdatePayload } from '../../../types';
import {
  platformManagementNav,
  platformUserProfile,
  platformWorkspaceNav,
} from '../../../services/mockData';
import { HospitalServiceError, hospitalService, isAbortError } from '../../../services/hospitalService';

export const HospitalEditPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const [hospital, setHospital] = useState<Hospital | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [serverFieldErrors, setServerFieldErrors] = useState<Partial<Record<string, string>>>({});

  const loadHospital = useCallback(async (signal?: AbortSignal) => {
    if (!id) return;
    setLoading(true);
    setLoadError(null);
    try {
      const data = await hospitalService.getHospital(id, { signal });
      setHospital(data);
    } catch (err) {
      if (isAbortError(err)) return;
      setLoadError(
        err instanceof HospitalServiceError
          ? err.message
          : 'Unable to load hospital profile.'
      );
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

  const handleSubmit = async (payload: HospitalProfileUpdatePayload) => {
    if (!hospital) return;
    setIsSubmitting(true);
    setServerError(null);
    setServerFieldErrors({});

    try {
      await hospitalService.updateHospitalProfile(hospital.id, payload);
      navigate(`/platform/hospitals/${hospital.id}`);
    } catch (err) {
      if (err instanceof HospitalServiceError) {
        setServerError(err.message);
        if (err.fieldErrors) {
          setServerFieldErrors(err.fieldErrors as Partial<Record<string, string>>);
        }
      } else {
        setServerError('Unable to save hospital profile. Please try again.');
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <DashboardLayout
      workspaceNav={platformWorkspaceNav}
      managementNav={platformManagementNav}
      userProfile={platformUserProfile}
      pageTitle="Edit Hospital Profile"
    >
      <div className="flex flex-col gap-4 max-w-[820px] mx-auto">
        <div>
          <Button
            variant="ghost"
            size="sm"
            icon={<ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />}
            onClick={() =>
              navigate(id ? `/platform/hospitals/${id}` : '/platform/hospitals')
            }
          >
            Back to Hospital Details
          </Button>
        </div>

        {loading && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-6 flex flex-col gap-4" aria-busy="true">
            <div className="h-6 w-1/3 rounded bg-[#f8f7fb] animate-pulse" />
            <div className="h-20 w-full rounded bg-[#f8f7fb] animate-pulse" />
            <div className="h-64 w-full rounded bg-[#f8f7fb] animate-pulse" />
          </div>
        )}

        {!loading && loadError && (
          <div
            role="alert"
            className="bg-white border border-[#eae8f1] rounded-[12px] p-8 flex flex-col items-center justify-center text-center gap-3"
          >
            <div className="w-10 h-10 rounded-full bg-[#fdf2f3] text-[#d95766] flex items-center justify-center">
              <AlertCircle className="w-5 h-5" aria-hidden="true" />
            </div>
            <p className="text-[14px] font-semibold text-[#202033]">Unable to Load Hospital</p>
            <p className="text-[12px] text-[#77778b]">{loadError}</p>
            <Button variant="outline" size="sm" onClick={() => navigate('/platform/hospitals')}>
              Return to Directory
            </Button>
          </div>
        )}

        {!loading && !loadError && hospital && (
          <div className="bg-white border border-[#eae8f1] rounded-[12px] p-5 md:p-6 flex flex-col gap-5">
            <div className="border-b border-[#eae8f1] pb-3.5">
              <div className="flex items-center gap-2.5 flex-wrap">
                <h2 className="text-[#202033] text-[18px] font-bold leading-tight">
                  Edit Hospital Profile
                </h2>
                <DemoModeBadge />
              </div>
              <p className="text-[#77778b] text-[11px] mt-1">
                Update mutable contact and profile fields. Protected tenant fields remain locked.
              </p>
            </div>

            <HospitalForm
              mode="edit-profile"
              initialHospital={hospital}
              isSubmitting={isSubmitting}
              serverError={serverError}
              serverFieldErrors={serverFieldErrors}
              onSubmit={handleSubmit}
              onCancel={() => navigate(`/platform/hospitals/${hospital.id}`)}
            />
          </div>
        )}
      </div>
    </DashboardLayout>
  );
};
