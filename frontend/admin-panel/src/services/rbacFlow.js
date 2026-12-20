export function resolvePortalsForRole(role, isSuperUser) {
  const portals = new Set();
  if (isSuperUser) {
    portals.add('platform');
    portals.add('hospital');
    portals.add('doctor');
    portals.add('clinic');
    portals.add('patients');
    portals.add('diagnostic');
    portals.add('pharmacy');
    portals.add('accounting');
    return Array.from(portals);
  }

  switch (role) {
    case 'hospital_admin':
      portals.add('hospital');
      portals.add('doctor');
      portals.add('clinic');
      portals.add('patients');
      portals.add('diagnostic');
      portals.add('pharmacy');
      portals.add('accounting');
      break;
    case 'doctor':
      portals.add('doctor');
      portals.add('diagnostic');
      portals.add('clinic');
      portals.add('patients');
      break;
    case 'nurse':
      portals.add('diagnostic');
      portals.add('patients');
      break;
    case 'receptionist':
      portals.add('clinic');
      portals.add('patients');
      portals.add('doctors');
      portals.add('diagnostic');
      break;
    case 'lab_technician':
      portals.add('diagnostic');
      break;
    case 'pharmacist':
      portals.add('pharmacy');
      break;
    case 'accountant':
      portals.add('accounting');
      break;
    default:
      break;
  }

  return Array.from(portals);
}

export function resolveDefaultRoute(portals, isSuperUser) {
  if (isSuperUser) return '/platform';
  if (portals.includes('hospital')) return '/hospital';
  if (portals.includes('doctor')) return '/doctor';
  if (portals.includes('clinic')) return '/clinic';
  if (portals.includes('diagnostic')) return '/diagnostic';
  if (portals.includes('pharmacy')) return '/pharmacy';
  if (portals.includes('accounting')) return '/accounting';
  if (portals.includes('patients')) return '/patients';
  return '/unauthorized';
}

export function resolveSidebarUserRole(activeEmployment, isPlatformSuperAdmin) {
  if (isPlatformSuperAdmin) return 'PLATFORM_SUPER_ADMIN';
  return activeEmployment?.role ?? 'general_staff';
}

export function canAccessRoute(allowedRoles, currentRole, isPlatformSuperAdmin) {
  if (isPlatformSuperAdmin) return true;
  if (!allowedRoles || allowedRoles.length === 0) return true;
  if (!currentRole) return false;
  return allowedRoles.includes(currentRole);
}

export function canManageDoctorsForRole(role, isPlatformSuperAdmin) {
  return Boolean(isPlatformSuperAdmin || role === 'hospital_admin');
}
