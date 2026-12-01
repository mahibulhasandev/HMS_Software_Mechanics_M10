import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { PlatformDashboard } from '../pages/platform/PlatformDashboard';
import { HospitalListPage } from '../pages/platform/hospitals/HospitalListPage';
import { HospitalDetailsPage } from '../pages/platform/hospitals/HospitalDetailsPage';
import { HospitalCreatePage } from '../pages/platform/hospitals/HospitalCreatePage';
import { HospitalEditPage } from '../pages/platform/hospitals/HospitalEditPage';
import { HospitalDashboard } from '../pages/hospital/HospitalDashboard';
import { PlaceholderPage } from '../components/layout/PlaceholderPage';
import {
  platformUserProfile,
  platformWorkspaceNav,
  platformManagementNav,
  hospitalUserProfile,
  hospitalWorkspaceNav,
  hospitalManagementNav,
} from '../services/mockData';

export const AppRoutes: React.FC = () => {
  return (
    <Routes>
      {/* Root redirect to Platform Super Admin by default */}
      <Route path="/" element={<Navigate to="/platform" replace />} />

      {/* Platform Super Admin Routes */}
      <Route path="/platform" element={<PlatformDashboard />} />
      <Route path="/platform/hospitals" element={<HospitalListPage />} />
      <Route path="/platform/hospitals/new" element={<HospitalCreatePage />} />
      <Route path="/platform/hospitals/:id" element={<HospitalDetailsPage />} />
      <Route path="/platform/hospitals/:id/edit" element={<HospitalEditPage />} />
      <Route
        path="/platform/employees"
        element={
          <PlaceholderPage
            title="Platform Employees"
            category="Employees"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />
      <Route
        path="/platform/doctors"
        element={
          <PlaceholderPage
            title="Doctors Directory"
            category="Doctors"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />
      <Route
        path="/platform/patients"
        element={
          <PlaceholderPage
            title="Patient Records"
            category="Patients"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />
      <Route
        path="/platform/departments"
        element={
          <PlaceholderPage
            title="Department Management"
            category="Departments"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />
      <Route
        path="/platform/appointments"
        element={
          <PlaceholderPage
            title="Appointments Overview"
            category="Appointments"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />
      <Route
        path="/platform/reports"
        element={
          <PlaceholderPage
            title="Platform Analytics & Reports"
            category="Reports"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />
      <Route
        path="/platform/users"
        element={
          <PlaceholderPage
            title="Platform Users & Credentials"
            category="Platform Users"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />
      <Route
        path="/platform/settings"
        element={
          <PlaceholderPage
            title="Platform System Settings"
            category="Settings"
            userProfile={platformUserProfile}
            workspaceNav={platformWorkspaceNav}
            managementNav={platformManagementNav}
          />
        }
      />

      {/* Hospital Admin Routes */}
      <Route path="/hospital" element={<HospitalDashboard />} />
      <Route
        path="/hospital/profile"
        element={
          <PlaceholderPage
            title="Hospital Profile & Configuration"
            category="Hospital Profile"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/employees"
        element={
          <PlaceholderPage
            title="Hospital Staff & Employees"
            category="Employees"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/doctors"
        element={
          <PlaceholderPage
            title="Doctor Schedules & Roster"
            category="Doctors"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/patients"
        element={
          <PlaceholderPage
            title="Hospital Patient Directory"
            category="Patients"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/departments"
        element={
          <PlaceholderPage
            title="Clinical & Administrative Departments"
            category="Departments"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/appointments"
        element={
          <PlaceholderPage
            title="Patient Appointments & OPD Schedule"
            category="Appointments"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/reports"
        element={
          <PlaceholderPage
            title="Hospital Performance Reports"
            category="Reports"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/roles"
        element={
          <PlaceholderPage
            title="Staff Roles & Access Permissions"
            category="Roles & Permissions"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />
      <Route
        path="/hospital/settings"
        element={
          <PlaceholderPage
            title="Hospital Tenant Settings"
            category="Settings"
            userProfile={hospitalUserProfile}
            workspaceNav={hospitalWorkspaceNav}
            managementNav={hospitalManagementNav}
          />
        }
      />

      {/* Catch-all fallback */}
      <Route path="*" element={<Navigate to="/platform" replace />} />
    </Routes>
  );
};
