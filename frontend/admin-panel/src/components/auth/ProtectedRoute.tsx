import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { EmployeeRole } from '../../types/auth';

interface ProtectedRouteProps {
  children: React.ReactNode;
  requireSuperAdmin?: boolean;
  allowedRoles?: EmployeeRole[];
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({
  children,
  requireSuperAdmin = false,
  allowedRoles,
}) => {
  const { isAuthenticated, isLoading, isPlatformSuperAdmin, activeEmployment, defaultRoute } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#f6f5fa] flex flex-col items-center justify-center gap-3 text-[#77778b]">
        <div className="w-8 h-8 border-2 border-[#6d4aff] border-t-transparent rounded-full animate-spin" />
        <p className="text-[13px] font-medium">Restoring session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requireSuperAdmin && !isPlatformSuperAdmin) {
    return <Navigate to={defaultRoute !== location.pathname ? defaultRoute : '/unauthorized'} replace />;
  }

  if (allowedRoles && allowedRoles.length > 0 && !isPlatformSuperAdmin) {
    const currentRole = activeEmployment?.role;
    if (!currentRole || !allowedRoles.includes(currentRole)) {
      return <Navigate to={defaultRoute !== location.pathname ? defaultRoute : '/unauthorized'} replace />;
    }
  }

  return <>{children}</>;
};
