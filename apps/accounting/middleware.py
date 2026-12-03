from django.db import connection, transaction
from django.http import JsonResponse

from .access_policy import membership_is_authorized
from .models import AccountingMembership


class AccountingHospitalContextMiddleware:
    PREFIX = "/api/accounting/"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request, *args, **kwargs):
        if not (
            request.path == "/api/accounting"
            or request.path.startswith(self.PREFIX)
        ):
            return self.get_response(request, *args, **kwargs)

        user = getattr(request, "user", None)

        if user is None or not user.is_authenticated or not user.is_active:
            return JsonResponse(
                {"detail": "Authentication required."},
                status=401,
            )

        with transaction.atomic():
            try:
                # Inner savepoint ensures database errors can roll back
                # before the cleanup queries execute.
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL ROLE hms_app")
                        cursor.execute(
                            "SELECT set_config('app.user_id', %s, true)",
                            [str(user.pk)],
                        )

                    membership = (
                        AccountingMembership.objects
                        .filter(user_id=user.pk, is_active=True)
                        .first()
                    )

                    if membership is None:
                        return JsonResponse(
                            {"detail": "Accounting access denied."},
                            status=403,
                        )

                    # The membership was resolved under RLS. Consult the
                    # shared Core/Hospital tables with the normal DB role,
                    # without granting hms_app access to those tables.
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL ROLE NONE")

                    if not membership_is_authorized(membership):
                        return JsonResponse(
                            {"detail": "Accounting access denied."},
                            status=403,
                        )

                    # All accounting API work remains under the restricted
                    # role and server-resolved tenant context.
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL ROLE hms_app")
                        cursor.execute(
                            "SELECT set_config('app.hospital_id', %s, true)",
                            [str(membership.hospital_id)],
                        )

                    request.accounting_hospital_id = membership.hospital_id
                    request.accounting_role = membership.role
                    request.accounting_actor_uuid = membership.actor_uuid

                    return self.get_response(request, *args, **kwargs)

            finally:
                with connection.cursor() as cursor:
                    cursor.execute("RESET ROLE")
                    cursor.execute(
                        "SELECT set_config('app.user_id', '', true)"
                    )
                    cursor.execute(
                        "SELECT set_config('app.hospital_id', '', true)"
                    )
