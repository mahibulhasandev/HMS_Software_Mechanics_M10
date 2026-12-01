import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { DashboardLayout } from '../../../components/layout/DashboardLayout';
import { Button } from '../../../components/common/Button';
import { HospitalForm } from '../../../components/hospitals/HospitalForm';
import { DemoModeBadge } from '../../../components/hospitals/DemoModeBadge';
import { HospitalCreatePayload } from '../../../types';
import {
  platformManagementNav,
  platformUserProfile,
  platformWorkspaceNav,
} from '../../../services/mockData';
import { HospitalServiceError, hospitalService } from '../../../services/hospitalService';

export const HospitalCreatePage: React.FC = () => {
  const navigate = useNavigate();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [serverFieldErrors, setServerFieldErrors] = useState<Partial<Record<string, string>>>({});

  const handleSubmit = async (payload: HospitalCreatePayload) => {
    setIsSubmitting(true);
    setServerError(null);
    setServerFieldErrors({});

    try {
      const created = await hospitalService.createHospital(payload);
      navigate(`/platform/hospitals/${created.id}`);
    } catch (err) {
      if (err instanceof HospitalServiceError) {
        setServerError(err.message);
        if (err.fieldErrors) {
          setServerFieldErrors(err.fieldErrors as Partial<Record<string, string>>);
        }
      } else {
        setServerError('Unable to register hospital. Please try again.');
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
      pageTitle="Register Hospital"
    >
      <div className="flex flex-col gap-4 max-w-[820px] mx-auto">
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

        <div className="bg-white border border-[#eae8f1] rounded-[12px] p-5 md:p-6 flex flex-col gap-5">
          <div className="border-b border-[#eae8f1] pb-3.5">
            <div className="flex items-center gap-2.5 flex-wrap">
              <h2 className="text-[#202033] text-[18px] font-bold leading-tight">
                Register New Hospital Tenant
              </h2>
              <DemoModeBadge />
            </div>
            <p className="text-[#77778b] text-[11px] mt-1">
              Provide hospital identity, contact details, initial status, and timezone.
            </p>
          </div>

          <HospitalForm
            mode="create"
            isSubmitting={isSubmitting}
            serverError={serverError}
            serverFieldErrors={serverFieldErrors}
            onSubmit={handleSubmit}
            onCancel={() => navigate('/platform/hospitals')}
          />
        </div>
      </div>
    </DashboardLayout>
  );
};
