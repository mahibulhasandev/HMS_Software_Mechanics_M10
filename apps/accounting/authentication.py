"""Reuse the identity verified before entering the restricted DB role."""
from rest_framework.authentication import SessionAuthentication


class AccountingAuthentication(SessionAuthentication):
    def authenticate(self, request):
        verified = getattr(request._request, "_accounting_verified_bearer", None)
        if verified is not None:
            # Middleware already validated token and user under the normal role.
            return verified
        # Session requests retain DRF's normal CSRF enforcement.
        return super().authenticate(request)
