# HMS Accounting — API integration guide

**Status:** Source-derived client handoff, not a new backend release
**Reviewed source:** `HMS_Accounting_Postman_Source.txt`, exported from the merged review of Accounting `0ab9867` and Develop `1ce8525`.
**Scope:** 22 Accounting URL patterns, 27 method/path operations; 4 supporting Core requests.
**Last prepared:** 2 December 2026.

The paired Postman collection and environment describe existing endpoints. The collection has been checked for JSON parsing, route coverage, and JavaScript syntax, and selected requests have now been exercised against disposable local HMS servers. See the manual smoke-test record below. Prior Django test results are separate from these client-side checks.

## 1. Local setup and safety

Import `HMS_Accounting.postman_collection.json` and `HMS_Accounting_Local.postman_environment.json` into the Postman desktop application. Select **HMS Accounting - Local disposable only**. The default `base_url` is `http://127.0.0.1:8000` (no trailing slash). An explicit loopback HTTP port is required by the collection script. Disable automatic redirects for this collection/request testing. Use a correctly migrated, isolated local demo database with no real financial or patient records, the configured `hms_app` role, and appropriately provisioned users, hospital, department and Accounting memberships. The ordinary sandbox database is not assumed to satisfy those prerequisites.

Do not point this collection at a production or shared hospital database. It creates accounts, invoices, payments, refunds, expenses and append-only ledger entries. Keep `allow_financial_writes=false` until the disposable database and expected hospital are confirmed. Set it back to `false` after testing. The script skips non-loopback requests and unapproved writes; these client-side checks are convenience protections, not server security or proof of database isolation. Do not run the entire collection blindly: login/logout and alternative financial lifecycle actions are mutually exclusive. Send requests individually.

No credentials, real hospital IDs, CSRF tokens, patient IDs or session cookies are embedded in the exported files. Enter credentials in local-only Postman values or an appropriate secret store, never shared/synced values. Do not export a populated environment or commit cookie/session data. The environment marks password and CSRF placeholders as secret; verify local-only storage in your Postman version. The cookie manager must be enabled. Use one host consistently (`127.0.0.1` and `localhost` have separate cookie contexts).

## 2. Authentication and authorization

The Accounting views use Django REST Framework `SessionAuthentication`, not bearer tokens or Basic authentication. The middleware authenticates the session user, resolves their active Accounting membership, validates active hospital and approved active Core employment, and executes Accounting work under `hms_app` with a server-derived tenant context. The client cannot choose the Accounting tenant using a header or payload. `X-Hospital-ID` appears only in the optional Core department lookup; do not use it to switch Accounting membership.

### Login in Postman

1. Select the environment. Set local `login_identifier` (email or phone) and `login_password` for an existing authorized local user.
2. For a fresh login, clear old local-host cookies in Postman's Cookies manager (or log out with the current CSRF token first). Do not disable server CSRF protection.
3. Send `00 Authentication and context / 01 Login` (`POST /api/core/auth/login/`). JSON: `{"identifier":"<email or phone>","password":"<password>"}`. A successful login returns HTTP 200 with `message`, `user` and `employments`. Django sets a session cookie; keep the cookie jar enabled.
4. Inspect the local host's cookies. Under default Django cookie settings, `sessionid` identifies the session and `csrftoken` supplies CSRF. Login rotates the CSRF secret. The login response script attempts to capture `csrftoken`; if not captured, copy its current value from Cookies into the local `csrf_token` environment variable. If the server uses nondefault cookie names or `CSRF_USE_SESSIONS`, confirm its configured CSRF acquisition method with the backend owner. Do not fabricate a CSRF token. Subsequent POST requests send `X-CSRFToken` from the current value alongside the cookie jar.
5. Send `02 Current user` (optional), then `01 Accounts / 01 List accounts / confirm tenant and role`. The latter response contains `hospital_id`, `role` and `accounts`. Check that the hospital matches your authorized disposable hospital, then manually set `hospital_id` to that UUID. The script stores `observed_hospital_id` and `observed_role`; both are cleared when logging in/out and before a new accounts check. A login's `employments` does not establish Accounting access by itself.
6. For department-dependent requests, use `04 List Core departments` if permitted and manually copy a valid same-hospital department UUID into `department_id`. If this lookup is denied, ask the team to provide the authorized local department ID. Do not bypass permissions.
7. To switch from accountant to admin, send Logout with the current CSRF token, set the admin's local credentials, log in again and repeat List accounts. Verify the hospital stays the same; keep workflow record IDs for that hospital. If switching hospitals, clear all record IDs and payment/refund/expense idempotency IDs before starting another workflow.

Core routes also have an `/api/` alias in the full project URL configuration, but `/api/core/` is used here for compatibility with the sandbox URL configuration.

### Role matrix

| Operation | Accounting admin | Accountant | Staff |
|---|---|---|---|
| Read Accounting data | Yes | Yes | Yes |
| Create accounts/categories/invoices/items; issue/void invoice; payment/refund | Yes | Yes | No |
| Create/submit/pay expense | Yes | Yes | No |
| Approve/reject/reverse expense | Yes | No | No |

All roles require an active session, active Accounting membership, active hospital and an approved active Core employee with a compatible role. Core `hospital_admin` maps to Accounting admin; Core `accountant` maps to Accounting accountant; read-only Accounting staff allows `general_staff`, `accountant`, or `hospital_admin` Core roles. Core role alone does not create membership. Superuser status is not an automatic Accounting grant. Existing middleware chooses the first active membership; multi-hospital switching is not a client-controlled feature.

## 3. Complete Accounting operation reference

Base prefix: `/api/accounting/`. Keep trailing slashes. `GET` responses are HTTP 200 unless an error occurs. Create operations typically return 201, but payment and refund return 200; expense creation can replay as 200. In the table, `{id}` is the appropriate record UUID, not a literal path segment. JSON response envelopes include the server-resolved `hospital_id`.

| Method | Relative path | Request / filters | Success / response key |
|---|---|---|---|
| GET | `accounts/` | None | 200 `accounts`, `role` |
| POST | `accounts/` | `name`, `account_type`, `account_number`, `opening_balance`, `is_active` | 201 `account` |
| GET | `income-categories/` | None | 200 `income_categories` |
| POST | `income-categories/` | `name`, `department_id` (optional in tested name-only example) | 201 `category` |
| GET | `expense-categories/` | None | 200 `expense_categories` |
| POST | `expense-categories/` | `name` | 201 `category` |
| GET | `invoices/` | None; latest 100 records | 200 `invoices` |
| POST | `invoices/` | `invoice_number`; optional `patient_id`, `patient_visit_id` | 201 `invoice` |
| POST | `invoices/{id}/items/` | `department_id`, `description`, `quantity`, `unit_price` | 201 `item` |
| POST | `invoices/{id}/issue/` | `{}` | 200 `invoice` |
| POST | `invoices/{id}/void/` | `{}`; unpaid eligible invoice | 200 `invoice` |
| POST | `payments/` | `payment_id`, `invoice_id`, `account_id`, `amount`, `method`, `reference_no` | 200 `payment` |
| POST | `refunds/` | `refund_id`, `original_payment_id`, `amount`, `method`, `reference_no` | 200 `payment` |
| GET | `expenses/` | `limit`, `offset`, optional `status` | 200 `expenses`, pagination |
| POST | `expenses/` | `expense_category_id`, `account_id`, `amount`, `description`; optional `expense_date`; optional UUID `Idempotency-Key` header | 201 new / 200 replay, `expense` |
| GET | `expenses/{id}/` | None | 200 `expense` |
| POST | `expenses/{id}/submit/` | `{}` | 200 `expense` |
| POST | `expenses/{id}/approve/` | `{}`; admin | 200 `expense` |
| POST | `expenses/{id}/reject/` | `{}`; admin | 200 `expense` |
| POST | `expenses/{id}/pay/` | `{"payment_confirmed":true}` | 200 `expense`, `transaction` |
| POST | `expenses/{id}/reverse/` | `return_confirmed` true, `return_reference`, `reason`; admin | 200 `expense`, `transaction` |
| GET | `transactions/` | `limit`, `offset`; optional `transaction_type`, `account_id`, `date_from`, `date_to` | 200 `transactions`, pagination |
| GET | `transactions/{id}/` | None | 200 `transaction` |
| GET | `accounts/balances/` | `limit`, `offset` | 200 `accounts`, pagination |
| GET | `accounts/{id}/balance/` | None | 200 `account` |
| GET | `reports/financial-summary/` | required `date_from`, `date_to`; optional `account_id`, `group_by` | 200 `summary`, `breakdown` |
| GET | `dashboard/` | required `date_from`, `date_to` | 200 `account_summary`, `invoice_summary`, `expense_summary`, `financial_summary`, `period` |

The collection includes concrete examples of all 27 operations, with the source-tested `cash` account and payment method. Full model choice sets are not required for the demo; consult model definitions or schema for additional account/payment choices. The payment/refund response uses HTTP 200 even when newly posted. No public payment list/detail, invoice detail, invoice item list, deletion or generic update route is present in the provided URL file. Do not invent endpoints or treat internal service functions as HTTP routes.

## 4. Manual demonstration workflow

After login and tenant verification, set `allow_financial_writes=true` only for a disposable database. Use the following sequence; do not run alternate void/reject/reverse branches as part of this standard flow.

1. Create cash account (`opening_balance` 1000.00). The response saves `account_id`.
2. Create income category using `department_id` and create expense category. The latter saves `expense_category_id`.
3. Create draft invoice (saves `invoice_id`); add a single manual item, quantity 1 at 500.00; issue the invoice. The example is a manual charge, not a verified clinical source item.
4. Record a 500.00 payment. `payment_id` and `payment_reference` are generated if empty and retained in the selected environment. The invoice should be paid. Re-send identical request only to check idempotency, not to create another payment.
5. Record a 100.00 refund. `refund_id` and `refund_reference` are generated if empty and retained. The invoice should become partially paid (net paid 400.00, outstanding 100.00).
6. Create a 50.00 expense with the generated UUID `Idempotency-Key` (saves `expense_id`). Submit it. Switch to same-hospital admin and approve. Switch back to accountant (or use authorized admin) and record confirmed payment. Do not send `payment_confirmed` unless the demo payment has actually been simulated.
7. Read ledger, balances, financial summary and dashboard. Set `date_from` and `date_to` to include the local hospital/server transaction dates. If unset, collection scripts initialize them to the current UTC calendar date; adjust if the server's local date differs.

Expected values for **this new account only**, assuming exactly one item, one payment, one refund and one paid expense, no other movements and all transactions in the selected period:

| Quantity | Amount |
|---|---:|
| Invoice total | 500.00 |
| Net invoice paid | 400.00 |
| Invoice outstanding | 100.00 |
| Opening account balance | 1,000.00 |
| Income movement | 500.00 |
| Refund movement | -100.00 |
| Expense movement | -50.00 |
| Net account movement | 350.00 |
| Current account balance | 1,350.00 |

There should be three ledger movements for this workflow. Filter report/list by the new `account_id` when checking account-specific amounts. Dashboard aggregates are hospital-wide and may include earlier demo data. These are calculated expected outcomes, not a recorded Postman run. The source's Django end-to-end test uses different example amounts.

Alternative branches: for void, create a separate eligible unpaid invoice and manually enter `void_invoice_id`; for rejection, create and submit a separate expense and enter `reject_expense_id`; for reversal, use a paid expense and the admin role with an actual simulated funds return, a nonblank reference and reason. Reversal preserves the original ledger and posts an offsetting entry. Do not attempt to approve an expense after rejection or pay an invoice after void. Review status before retrying state transitions.

## 5. Frontend implementation notes

### Money and retries

Send decimal amounts as JSON strings (e.g. `"500.00"`), especially payment, refund and expense serializers which reject float/boolean amounts. Quantities are positive integers; invoice unit price is nonnegative with at most two decimal places. Use decimal arithmetic or integer minor units in frontend computations; display server-calculated totals. Do not authorize price, tenant, actor or status from client input. Invoice create only accepts the three named fields; the manual item endpoint only accepts its four fields. Never use it as a substitute for verified clinical source billing.

Payment and refund each require a client-generated UUID and reference. Persist the exact original payload before sending. Retry the same operation with the same UUID and payload, not a newly generated UUID. The collection generates values only when empty, so manually clear the corresponding ID AND reference when starting an explicitly new operation. If the previous request timed out, do not clear them until the outcome is reconciled. For expenses, the optional UUID `Idempotency-Key` provides replay with HTTP 200 and `Idempotency-Replayed: true` for matching actor and fingerprint; new keyed creation returns 201 and `false`. Reusing the key with a changed request yields 409. The collection uses this header. Only clear it when creating a deliberate new expense. Account/category/invoice creation and manual invoice item addition are not documented as general idempotent actions; do not blindly retry them after a timeout.

### Invoice and expense state

Invoice create starts `draft`. Add items before issue, then record payment(s); status may progress to `partially_paid` or `paid`. Refunds change net paid amount and may return the invoice to an outstanding state. Void is an alternate unpaid path, not deletion. No generic status-update API is exposed. Expense lifecycle: `draft` → `pending_approval` → `approved` → `paid`, with alternate rejection and authorized reversal. Approve/reject/reverse are server-restricted to Accounting admin. The pay/reverse serializers require literal JSON boolean `true`; no UI should default these confirmations to true for real payments.

### Lists, balances, reports and dashboard

The invoice list returns the latest 100 records, without a pagination interface in this view. Expense, ledger and account-balance lists accept limit/offset (default 50, maximum 100); response includes `count`, `next`, `previous` and the list key. Follow `next` where appropriate, with trusted same-origin URLs. Expense list has an optional status filter. Ledger filters include account, type and inclusive date interval. Dates are `YYYY-MM-DD`. Financial summary and dashboard require both dates, with end not earlier than start and a maximum difference of 365 days (366 inclusive days). Report grouping is `summary`, `date`, or `category`; grouped requests reject more than 1000 groups. The dashboard's financial section is period-specific; balances, outstanding invoices and expense state summaries are current snapshots, not restricted to the selected period. Its account and recent transaction previews are limited to 10. The ledger is read-only and append-only; do not calculate balances from a single paginated page.

### Session-based frontend calls

A same-origin web frontend is preferred. Send cookies, and include the current CSRF token in `X-CSRFToken` for unsafe requests. If separately hosted, CORS, trusted origins, cookie security attributes and credential inclusion must be agreed and configured by the backend team; these settings were not part of the supplied export. No changes to CSRF or RLS are needed for client convenience.

Example (same-origin, after valid login and confirmed test context):

```javascript
async function accountingRequest(path, { method = 'GET', body, csrfToken, idempotencyKey } = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') {
    if (!csrfToken) throw new Error('Current CSRF token required');
    headers['X-CSRFToken'] = csrfToken;
  }
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
  const response = await fetch('/api/accounting/' + path, {
    method, headers, credentials: 'same-origin',
    ...(body === undefined ? {} : { body: JSON.stringify(body) })
  });
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error('Accounting request failed'), {
    status: response.status, data
  });
  return data;
}
```

Keep paths trusted and fixed by UI code. The application must supply the current CSRF token using its configured acquisition mechanism. Do not infer authorization from visibility of UI controls; server validation is decisive.

### Error handling

| Status | Handling |
|---|---|
| 400 | Show validation detail; check exact field names, types, business state, amount or date interval. |
| 401 | Session missing or inactive on Accounting middleware; authenticate again. |
| 403 | Missing/invalid membership, insufficient role or CSRF failure; check session, role and token, not bypass. |
| 404 | Unknown or out-of-tenant financial record, or missing route; confirm URL and context. |
| 409 | Expense idempotency conflict or inconsistent ledger on balances/reports/dashboard; reconcile or escalate, not blind retry. |
| 5xx / network timeout | Outcome may be uncertain. Reconcile first, use stable idempotency IDs where supported. |

Response assertions in the collection check status codes, JSON, response keys, tenant identity (when set), and selected lifecycle/idempotency values. They are smoke assertions, not exhaustive security or accounting verification. To manually verify denial, use a dedicated local staff or unauthorized account; the collection write guard intentionally skips write requests when the observed role is not authorized. Existing backend tests cover denial, tenant isolation, CSRF, financial integrity and concurrency scenarios.

## 6. Pending integration items (not in this collection)

- `/api/accounting/invoices/{invoice_id}/source-items/` is a review-only prototype and is not exposed by the supplied URL configuration. Do not implement frontend calls to it yet.
- Internal Clinic, Diagnostic and Pharmacy adapters are not production HTTP endpoints. Production restricted-role functions, least-privilege ownership and lifecycle policies require team approval.
- Historical/follow-up consultation fees, pharmacy discounts, sale invoice linking and Diagnostic report release/synchronization require agreed policies. Blood Bank/Emergency integration awaits source modules.
- The prior latest-develop test review reported 613 passed and one skipped across separate suites, with a test-only Clinic cleanup adapter and full URL configuration for departmental suites. That result is separate from the manual Postman smoke-test record below.

## 7. Manual Postman smoke-test record

Tested source baseline: Accounting `0ab9867` merged for review with Develop `1ce8525`. Home and office PCs used different disposable PostgreSQL databases; the results are not a single continuous end-to-end run.

- Session login, tenant and role verification, account/category creation, invoice creation/item/issue/list: successful responses observed in the review conversation.
- Payment and refund: reported successful by the operator on the office PC; detailed response bodies and exact-retry results were not independently inspected.
- Expense creation, submission, administrator approval and payment: reported successful by the operator. The collection's accountant approval guard skipped the request before transmission; this was not a live HTTP 403 test.
- Home PC expense reversal: response showed status `reversed` and a new reversal transaction for 50.00. The ledger retained the original expense transaction for 50.00; the reversal referenced its ID.
- Home PC ledger, account balance, financial summary and dashboard response bodies were inspected. Opening and final balances were 1000.00, expense outflow and reversal inflow were each 50.00, net movement was 0.00, and the ledger contained two transactions. Report and dashboard totals agreed for 2–3 December 2026. The intermediate balance of 950.00 is inferred from the ledger, not a separately captured balance response.
- Remaining live coverage is not claimed for every operation, alternate lifecycle actions (void/reject), exact retries, all report groupings or all negative cases. Refer to automated backend tests for their separate coverage.

The collection and blank environment remain unchanged from the original generated files. The production departmental billing API remains disabled; team approval is pending.

## 8. Handoff checklist

- [ ] Import collection and local environment; use a disposable migrated server.
- [ ] Confirm session/CSRF and tenant using List accounts, initially read-only.
- [ ] Confirm a real same-hospital department ID before creating manual items.
- [ ] Run the standard demo sequence manually and verify expected account-specific results.
- [ ] Verify alternative lifecycle actions on separate records if needed.
- [ ] Reset `allow_financial_writes=false`, log out, and clear local secret values/cookies.
- [ ] Share only the blank environment, collection and this guide with the frontend team.
- [ ] Commit only the intended handoff files after review; never commit populated environments, database dumps or credentials.

### Source basis and tool references

HMS export: `apps/accounting/urls.py`, `api_views.py`, `serializers.py`, `category_api.py`, `invoice_api.py`, `invoice_actions_api.py`, `payment_api.py`, `expense_api.py`, `transaction_api.py`, `balance_api.py`, `report_api.py`, `dashboard_api.py`, `middleware.py`, `permissions.py`, `access_policy.py`, `test_end_to_end.py`, `test_api_http.py`; `apps/core/urls.py`, `views.py`, `serializers.py`; `hms/urls.py`.

Postman scripting references: [Skip a request](https://learning.postman.com/docs/tests-and-scripts/write-scripts/postman-sandbox-reference/pm-execution/); [Cookie manager](https://learning.postman.com/docs/use/send-requests/response-data/cookies/). Use a recent desktop release supporting `pm.execution.skipRequest()`.
