import React, { useState } from 'react';
import { DashboardLayout } from '../../components/layout/DashboardLayout';
import { MetricCard } from '../../components/dashboard/MetricCard';
import { ActivityOverviewChart } from '../../components/dashboard/ActivityOverviewChart';
import { RecentActivityList } from '../../components/dashboard/RecentActivityList';
import { RecentRecordsTable } from '../../components/dashboard/RecentRecordsTable';
import { QuickActionsPanel } from '../../components/dashboard/QuickActionsPanel';
import { Button } from '../../components/common/Button';
import {
  hospitalUserProfile,
  hospitalWorkspaceNav,
  hospitalManagementNav,
  hospitalMetrics,
  default12MonthsChart,
  hospitalRecentActivities,
  hospitalUpcomingAppointments,
  hospitalQuickActions,
} from '../../services/mockData';

export const HospitalDashboard: React.FC = () => {
  const [modalMessage, setModalMessage] = useState<string | null>(null);

  const handleAction = (actionKey: string) => {
    setModalMessage(`Action triggered: ${actionKey}`);
  };

  return (
    <DashboardLayout
      workspaceNav={hospitalWorkspaceNav}
      managementNav={hospitalManagementNav}
      userProfile={hospitalUserProfile}
    >
      <div className="flex flex-col gap-[16px] md:gap-[18px] max-w-[1440px] mx-auto">
        {/* Welcome Row */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-col gap-[4px]">
            <h2 className="text-[#202033] text-[19px] md:text-[21px] font-bold leading-tight">
              Welcome back, Admin
            </h2>
            <p className="text-[#77778b] text-[10px] md:text-[11px] font-normal leading-tight">
              Here is what is happening at your hospital today.
            </p>
          </div>

          <Button
            variant="primary"
            size="md"
            onClick={() => handleAction('add-employee')}
            className="self-start sm:self-auto shrink-0"
          >
            ＋ Add Employee
          </Button>
        </div>

        {/* Metrics Grid (4 items) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-[10px] md:gap-[13px] w-full">
          {hospitalMetrics.map((metric) => (
            <MetricCard key={metric.id} metric={metric} />
          ))}
        </div>

        {/* Analytics Row: Patient Activity Chart + Recent Activity */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-[14px] w-full">
          <ActivityOverviewChart
            title="Patient Activity"
            subtitle="Appointments and patient visits over the last 12 months"
            data={default12MonthsChart}
          />
          <RecentActivityList
            title="Recent Activity"
            activities={hospitalRecentActivities}
          />
        </div>

        {/* Records and Actions Row: Upcoming Appointments + Quick Actions */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-[14px] w-full">
          <div className="lg:col-span-8">
            <RecentRecordsTable
              type="appointments"
              title="Upcoming Appointments"
              data={hospitalUpcomingAppointments}
            />
          </div>
          <div className="lg:col-span-4">
            <QuickActionsPanel
              title="Quick Actions"
              actions={hospitalQuickActions}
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
