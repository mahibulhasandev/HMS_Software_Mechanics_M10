import React, { Suspense, lazy } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { LoginPage } from '../pages/auth/LoginPage';
import { ProtectedRoute } from '../components/auth/ProtectedRoute';
import { PlaceholderPage } from '../components/layout/PlaceholderPage';
import { Button } from '../components/common/Button';
import { useAuth } from '../context/AuthContext';

const PlatformDashboard = lazy(() =>
  import('../pages/platform/PlatformDashboard').then((m) => ({ default: m.PlatformDashboard }))
);
const HospitalListPage = lazy(() =>
  import('../pages/platform/hospitals/HospitalListPage').then((m) => ({ default: m.HospitalListPage }))
);
const HospitalDetailsPage = lazy(() =>
  import('../pages/platform/hospitals/HospitalDetailsPage').then((m) => ({ default: m.HospitalDetailsPage }))
);
const HospitalCreatePage = lazy(() =>
  import('../pages/platform/hospitals/HospitalCreatePage').then((m) => ({ default: m.HospitalCreatePage }))
);
const HospitalEditPage = lazy(() =>
  import('../pages/platform/hospitals/HospitalEditPage').then((m) => ({ default: m.HospitalEditPage }))
);
const HospitalDashboard = lazy(() =>
  import('../pages/hospital/HospitalDashboard').then((m) => ({ default: m.HospitalDashboard }))
);
const HospitalEmployeesPage = lazy(() =>
  import('../pages/hospital/HospitalEmployeesPage').then((m) => ({ default: m.HospitalEmployeesPage }))
);
const HospitalDepartmentsPage = lazy(() =>
  import('../pages/hospital/HospitalDepartmentsPage').then((m) => ({ default: m.HospitalDepartmentsPage }))
);
const HospitalProfilePage = lazy(() =>
  import('../pages/hospital/HospitalProfilePage').then((m) => ({ default: m.HospitalProfilePage }))
);
const HospitalDoctorsPage = lazy(() =>
  import('../pages/hospital/HospitalDoctorsPage').then((m) => ({ default: m.HospitalDoctorsPage }))
);
const PatientsPage = lazy(() =>
  import('../pages/patients/PatientsPage').then((m) => ({ default: m.PatientsPage }))
);
const ClinicPortalPage = lazy(() =>
  import('../pages/clinic/ClinicPortalPage').then((m) => ({ default: m.ClinicPortalPage }))
);
const DoctorPortalPage = lazy(() =>
  import('../pages/doctor/DoctorPortalPage').then((m) => ({ default: m.DoctorPortalPage }))
);
const DiagnosticPage = lazy(() =>
  import('../pages/diagnostic/DiagnosticPage').then((m) => ({ default: m.DiagnosticPage }))
);
const PharmacyPage = lazy(() =>
  import('../pages/pharmacy/PharmacyPage').then((m) => ({ default: m.PharmacyPage }))
);
const AccountingPage = lazy(() =>
  import('../pages/accounting/AccountingPage').then((m) => ({ default: m.AccountingPage }))
);
import {
  platformUserProfile,
  platformWorkspaceNav,
  platformManagementNav,
  hospitalUserProfile,
  hospitalWorkspaceNav,
  hospitalManagementNav,
} from '../services/mockData';

const HomeRedirect: React.FC = () => {
  const { isAuthenticated, isLoading, defaultRoute } = useAuth();
  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#f6f5fa] flex items-center justify-center text-[13px] text-[#77778b]">
        Restoring session...
      </div>
    );
  }
  return <Navigate to={isAuthenticated ? defaultRoute : '/login'} replace />;
};

const UnauthorizedPage: React.FC = () => {
  const { logout, user, employments, isPlatformSuperAdmin, hospitalAccessMessage } = useAuth();
  const isHospitalSuspended = !isPlatformSuperAdmin && Boolean(hospitalAccessMessage);
  const isPendingApproval = !isPlatformSuperAdmin && !isHospitalSuspended && employments.length === 0;
  return (
    <div className="min-h-screen bg-[#f6f5fa] flex items-center justify-center p-4">
      <div className="max-w-md w-full bg-white border border-[#eae8f1] rounded-[14px] p-7 text-center shadow-sm">
        <h1 className="text-[18px] font-bold text-[#202033] mb-2">
          {isHospitalSuspended
            ? 'Hospital Access Suspended'
            : isPendingApproval
              ? 'Account Pending Approval'
              : 'Portal Access Unavailable'}
        </h1>
        <p className="text-[13px] text-[#77778b] mb-5">
          {isHospitalSuspended
            ? hospitalAccessMessage
            : isPendingApproval
              ? `Your account (${user?.email ?? 'staff'}) is authenticated, but you do not currently have an approved active hospital employment. Please contact your Hospital Administrator to approve or activate your employment.`
              : user?.email
                ? `Your account (${user.email}) does not currently have an authorized portal role for this phase.`
                : 'You do not have permission to view this portal.'}
        </p>
        <Button onClick={() => void logout()} className="justify-center w-full">
          Sign Out
        </Button>
      </div>
    </div>
  );
};

export const AppRoutes: React.FC = () => {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[#f6f5fa] flex items-center justify-center text-[13px] text-[#77778b]">
          Loading portal...
        </div>
      }
    >
      <Routes>
      {/* Public Authentication Route */}
      <Route path="/login" element={<LoginPage />} />
      <Route path="/unauthorized" element={<UnauthorizedPage />} />

      {/* Root redirect based on authenticated role */}
      <Route path="/" element={<HomeRedirect />} />

      {/* Platform Super Admin Routes */}
      <Route
        path="/platform"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlatformDashboard />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/hospitals"
        element={
          <ProtectedRoute requireSuperAdmin>
            <HospitalListPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/hospitals/new"
        element={
          <ProtectedRoute requireSuperAdmin>
            <HospitalCreatePage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/hospitals/:id"
        element={
          <ProtectedRoute requireSuperAdmin>
            <HospitalDetailsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/hospitals/:id/edit"
        element={
          <ProtectedRoute requireSuperAdmin>
            <HospitalEditPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/employees"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Platform Employees"
              category="Employees"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/doctors"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Doctors Directory"
              category="Doctors"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/patients"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Patient Records"
              category="Patients"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/departments"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Department Management"
              category="Departments"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/appointments"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Appointments Overview"
              category="Appointments"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/reports"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Platform Analytics & Reports"
              category="Reports"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/users"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Platform Users & Credentials"
              category="Platform Users"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/platform/settings"
        element={
          <ProtectedRoute requireSuperAdmin>
            <PlaceholderPage
              title="Platform System Settings"
              category="Settings"
              userProfile={platformUserProfile}
              workspaceNav={platformWorkspaceNav}
              managementNav={platformManagementNav}
            />
          </ProtectedRoute>
        }
      />

      {/* Hospital Admin Routes */}
      <Route
        path="/hospital"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <HospitalDashboard />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/profile"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <HospitalProfilePage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/employees"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <HospitalEmployeesPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/doctors"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <HospitalDoctorsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/patients"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <PatientsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/departments"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <HospitalDepartmentsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/appointments"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <ClinicPortalPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/reports"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <HospitalDashboard />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/roles"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <PlaceholderPage
              title="Staff Roles & Access Permissions"
              category="Roles & Permissions"
              userProfile={hospitalUserProfile}
              workspaceNav={hospitalWorkspaceNav}
              managementNav={hospitalManagementNav}
            />
          </ProtectedRoute>
        }
      />
      <Route
        path="/hospital/settings"
        element={
          <ProtectedRoute allowedRoles={['hospital_admin']}>
            <PlaceholderPage
              title="Hospital Tenant Settings"
              category="Settings"
              userProfile={hospitalUserProfile}
              workspaceNav={hospitalWorkspaceNav}
              managementNav={hospitalManagementNav}
            />
          </ProtectedRoute>
        }
      />

      {/* Role-Aware Department Portals (Nurse & Blood Bank excluded) */}
      <Route
        path="/doctor"
        element={
          <ProtectedRoute allowedRoles={['doctor', 'hospital_admin']}>
            <DoctorPortalPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/clinic"
        element={
          <ProtectedRoute allowedRoles={['doctor', 'receptionist', 'hospital_admin']}>
            <ClinicPortalPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/doctors"
        element={
          <ProtectedRoute allowedRoles={['receptionist', 'hospital_admin']}>
            <HospitalDoctorsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/patients"
        element={
          <ProtectedRoute allowedRoles={['doctor', 'receptionist', 'nurse', 'hospital_admin']}>
            <PatientsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/diagnostic"
        element={
          <ProtectedRoute allowedRoles={['lab_technician', 'hospital_admin', 'nurse', 'doctor', 'receptionist']}>
            <DiagnosticPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/pharmacy"
        element={
          <ProtectedRoute allowedRoles={['pharmacist', 'hospital_admin']}>
            <PharmacyPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/accounting"
        element={
          <ProtectedRoute allowedRoles={['accountant', 'hospital_admin']}>
            <AccountingPage />
          </ProtectedRoute>
        }
      />

      {/* Catch-all fallback */}
      <Route path="*" element={<HomeRedirect />} />
      </Routes>
    </Suspense>
  );
};
