import type { DoctorProfileItem, EmployeeItem } from '../types/staff';

type DoctorProfileRowState =
  | { kind: 'profile'; name: string; doctorCode: string; departmentId: string; status: DoctorProfileItem['status'] }
  | { kind: 'create' }
  | { kind: 'ineligible' }
  | { kind: 'not_doctor' };

export function getDoctorProfileRowState(
  employee: EmployeeItem,
  doctorProfile?: DoctorProfileItem
): DoctorProfileRowState;

export function toActiveDoctorOptions(
  doctors: Array<{
    id: string;
    first_name: string;
    last_name: string;
    doctor_code: string;
    status: string;
  }>
): Array<{ id: string; label: string }>;

export function doctorDropdownPlaceholder(args: {
  loading: boolean;
  error: boolean;
  doctors: Array<{ id: string }>;
}): string;

export function createDoctorProfileAndRefresh<T>(
  payload: unknown,
  createProfile: (payload: unknown) => Promise<T>,
  refresh: () => Promise<unknown>
): Promise<T>;
