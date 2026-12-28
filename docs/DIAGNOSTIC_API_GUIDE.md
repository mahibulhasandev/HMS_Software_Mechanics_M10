# Diagnostic Department API & Workflow Guide

Base URL (local): `http://localhost:8001/api/diagnostic/`

## Required Headers & Multi-Hospital Isolation
- Authenticate via session (`SessionAuthentication`) as an active, approved hospital employee (or superuser).
- Send `X-Hospital-Id: <hospital_uuid>` on scoped requests.
- Cross-hospital access and changing `hospital_id` on existing records are blocked.

## Core Endpoints
- `test-categories/` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`)
- `diagnostic-tests/` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) — supports `?hospital_id=...&category=...&sample_type=...&is_active=...&search=...`
- `test-orders/` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) — supports `?patient=<id>&patient_visit=<id>&source_type=...&status=...&search=...`
- `test-order-items/` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) — supports `?test_order=...&diagnostic_test=...&status=...`
- `test-results/` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) — supports `?test_order_item=...&flag=abnormal&search=...`
- `diagnostic-reports/` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) — supports `?test_order=...&status=...&released_at=...`
- `report-access/<str:token>/` (`GET`) — patient bearer-token access for verified and released reports.

## Custom Workflow Actions
1. `POST test-orders/{id}/attach-to-invoice/`
   - Body: `{"invoice_id": "<uuid>", "department_id": "<uuid>"}`
   - Links order items to active invoice items and triggers report release sync when invoices are `PAID`.
2. `POST test-order-items/{id}/collect-sample/`
   - Marks item `sample_collected`, records `sample_collected_at` and `processed_by_hospital_user_id`, and syncs `TestOrder` status.
   - Blocked (`400`) when item status is `cancelled` or `completed`.
3. `POST test-results/`
   - Creates result with optional `flag` (e.g., `abnormal`), moves `ordered`/`sample_collected` item to `processing`, and syncs `TestOrder` status.
   - Blocked (`400`) when target `test_order_item` is `cancelled`.
4. `POST diagnostic-reports/{id}/submit-for-verification/`
   - Transitions `draft` -> `ready_for_verification` (requires `summary` or `file_url`).
5. `POST diagnostic-reports/{id}/verify/`
   - Verifier role action; transitions `ready_for_verification` -> `verified`, records verifier and `verified_at`, and releases report if all non-cancelled items are on `PAID` invoices.
6. `POST diagnostic-reports/{id}/issue-access-token/` & `POST diagnostic-reports/{id}/revoke-access-tokens/`
   - Issues/revokes hashed patient report access tokens (only for `verified` and released reports).
7. `POST diagnostic-reports/{id}/record-delivery/`
   - Body: `{"method": "digital" | "printed", "delivered_to": "...", "notes": "..."}`
   - Blocked (`400`) until report is `verified` and released (`released_at` set).
