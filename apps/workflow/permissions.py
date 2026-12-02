from rest_framework.exceptions import PermissionDenied

from apps.core.models import EmployeeRole
from apps.patients.permissions import get_active_employee_for_hospital


def authorize_management_override(user, hospital_id):
    """
    Authorizes Management override actions (cancel required task, unblock,
    force-complete workflow, retry failed events).
    - Superusers are authorized across hospitals (returns None as actor_employee).
    - Otherwise requires an active, approved Employee in `hospital_id` with
      role == EmployeeRole.HOSPITAL_ADMIN.
    """
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Authentication is required.")

    if user.is_superuser:
        return None

    employee = get_active_employee_for_hospital(user, hospital_id)
    if not employee or employee.role != EmployeeRole.HOSPITAL_ADMIN:
        raise PermissionDenied("Only same-hospital Hospital Administrators or superusers may perform workflow overrides.")

    return employee


def authorize_department_actor(user, hospital_id, department_type):
    """
    Authorizes a department user to trigger/update tasks belonging to their
    hospital and department.
    """
    if not user or not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Authentication is required.")

    if user.is_superuser:
        return None

    employee = get_active_employee_for_hospital(user, hospital_id)
    if not employee:
        raise PermissionDenied("You do not have active, approved employee access for this hospital.")

    if employee.role == EmployeeRole.HOSPITAL_ADMIN:
        return employee

    role_to_departments = {
        EmployeeRole.DOCTOR: {"clinical"},
        EmployeeRole.NURSE: {"clinical", "nursing"},
        EmployeeRole.RECEPTIONIST: {"administrative", "clinical"},
        EmployeeRole.PHARMACIST: {"pharmacy"},
        EmployeeRole.LAB_TECHNICIAN: {"diagnostic"},
        EmployeeRole.ACCOUNTANT: {"accounting"},
    }
    allowed_depts = role_to_departments.get(employee.role, set())
    if department_type not in allowed_depts:
        raise PermissionDenied(f"Role '{employee.role}' cannot modify '{department_type}' workflow tasks.")

    return employee
