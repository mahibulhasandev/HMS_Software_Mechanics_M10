import React, { useState } from 'react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { MetricCard } from '../../components/dashboard/MetricCard';
import { ActivityOverviewChart } from '../../components/dashboard/ActivityOverviewChart';
import { RecentActivityList } from '../../components/dashboard/RecentActivityList';
import { RecentRecordsTable } from '../../components/dashboard/RecentRecordsTable';
import { QuickActionsPanel } from '../../components/dashboard/QuickActionsPanel';
import { Button } from '../../components/common/Button';
import {
  platformUserProfile,
  platformWorkspaceNav,
  platformManagementNav,
  platformMetrics,
  default12MonthsChart,
  platformRecentActivities,
  platformRecentHospitals,
  platformQuickActions,
} from '../../services/mockData';

export const PlatformDashboard: React.FC = () => {
  const [modalMessage, setModalMessage] = useState<string | null>(null);

  const handleAction = (actionKey: string) => {
    setModalMessage(`Action triggered: ${actionKey}`);
  };

  return (
    <DashboardLayout
      workspaceNav={platformWorkspaceNav}
      managementNav={platformManagementNav}
      userProfile={platformUserProfile}
    >
      <div className="flex flex-col gap-[16px] md:gap-[18px] max-w-[1440px] mx-auto">
        {/* Welcome Row */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-col gap-[4px]">
            <h2 className="text-[#202033] text-[19px] md:text-[21px] font-bold leading-tight">
              Platform at a glance
            </h2>
            <p className="text-[#77778b] text-[10px] md:text-[11px] font-normal leading-tight">
              Monitor hospitals and platform-wide operations.
            </p>
          </div>

          <Button
            variant="primary"
            size="md"
            onClick={() => handleAction('add-hospital')}
            className="self-start sm:self-auto shrink-0"
          >
            ＋ Add Hospital
          </Button>
        </div>

        {/* Metrics Grid (4 items) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-[10px] md:gap-[13px] w-full">
          {platformMetrics.map((metric) => (
            <MetricCard key={metric.id} metric={metric} />
          ))}
        </div>

        {/* Analytics Row: Hospital Growth Chart + Recent Activity */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-[14px] w-full">
          <ActivityOverviewChart
            title="Hospital Growth"
            subtitle="Hospital registrations over the last 12 months"
            data={default12MonthsChart}
          />
          <RecentActivityList
            title="Recent Activity"
            activities={platformRecentActivities}
          />
        </div>

        {/* Records and Actions Row: Recently Added Hospitals + Quick Actions */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-[14px] w-full">
          <div className="lg:col-span-8">
            <RecentRecordsTable
              type="hospitals"
              title="Recently Added Hospitals"
              data={platformRecentHospitals}
            />
          </div>
          <div className="lg:col-span-4">
            <QuickActionsPanel
              title="Quick Actions"
              actions={platformQuickActions}
              onActionClick={handleAction}
            />
          </div>
        </div>
      </div>

      {/* Action Notification Toast/Modal */}
      {modalMessage && (
        <div className="fixed bottom-5 right-5 z-50 bg-[#202033] text-white text-[12px] px-4 py-2.5 rounded-[8px] shadow-lg flex items-center gap-3">
          <span>{modalMessage}</span>
          <button
            onClick={() => setModalMessage(null)}
            className="text-[#a2a0b0] hover:text-white"
          >
            ✕
          </button>
        </div>
      )}
    </DashboardLayout>
  );
};
