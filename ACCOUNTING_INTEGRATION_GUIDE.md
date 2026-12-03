# HMS Accounting Module

## 1. Overview

The Accounting module provides hospital-scoped billing,
payment, refund, expense management, financial ledger,
account balances, reporting and dashboard functionality.

Technology:
- Django
- Django REST Framework
- PostgreSQL
- Session Authentication
- Role-Based Access Control (RBAC)
- Row-Level Security (RLS)

## 2. Implementation Status

Implemented and tested:

- Account management
- Income and expense categories
- Invoice creation and manual billing items
- Invoice issue and void operations
- Partial and full payments
- Payment refunds
- Expense approval and payment lifecycle
- Expense reversal
- Append-only transaction ledger
- Account balance calculation
- Financial summary reporting
- Accounting dashboard
- Hospital tenant isolation
- Core Employee authorization
- Patient and visit reference validation
- Payment and refund concurrency protection
- Expense creation idempotency
- Financial amount validation

## 3. Database Architecture

Accounting tables:

| Table | Responsibility |
|---|---|
| accounting_memberships | Accounting access and actor identity |
| accounts | Financial accounts |
| income_categories | Income classification |
| expense_categories | Expense classification |
| invoices | Patient billing records |
| invoice_items | Individual billing charges |
| payments | Payments and refunds |
| expenses | Hospital expenditure |
| transactions | Financial ledger |

Database protections include:

- Composite hospital ownership constraints
- Unique invoice numbers per hospital
- Payment reference uniqueness
- Financial amount constraints
- Payment and expense source integrity
- Posted record protection
- Append-only transaction ledger
- Duplicate billing source constraints
- Expense idempotency constraints
- Forced row-level security

## 4. API Endpoints

Base URL: /api/accounting/

| Method | Endpoint |
|---|---|
| GET, POST | accounts/ |
| GET, POST | income-categories/ |
| GET, POST | expense-categories/ |
| GET, POST | invoices/ |
| POST | invoices/{id}/items/ |
| POST | invoices/{id}/issue/ |
| POST | invoices/{id}/void/ |
| POST | payments/ |
| POST | refunds/ |
| GET, POST | expenses/ |
| GET | expenses/{id}/ |
| POST | expenses/{id}/submit/ |
| POST | expenses/{id}/approve/ |
| POST | expenses/{id}/reject/ |
| POST | expenses/{id}/pay/ |
| POST | expenses/{id}/reverse/ |
| GET | transactions/ |
| GET | transactions/{id}/ |
| GET | accounts/balances/ |
| GET | accounts/{id}/balance/ |
| GET | reports/financial-summary/ |
| GET | dashboard/ |

All Accounting API requests require authentication
and an authorized Accounting membership.

Unsafe HTTP requests using session authentication
must satisfy CSRF protection.

## 5. Authorization

| Role | General access |
|---|---|
| Admin | Read and authorized financial operations |
| Accountant | Read and authorized accounting operations |
| Staff | Read-only |

Expense approval and other sensitive operations
have additional action-specific permission checks.

Hospital context is resolved from server-side membership.
Client-supplied hospital headers cannot override it.

When Core is installed, an active and approved Employee
with a compatible role is required.

An Accounting membership is not automatically created
from a Core Employee record.

Integrated deployments must enable Core.
The standalone configuration is for development compatibility.

## 6. Invoice Workflow

Draft invoice
-> Add invoice items
-> Issue invoice
-> Receive payment
-> Partially paid or paid

Unpaid draft or issued invoices without payment history
may be voided.

Payments cannot exceed the remaining invoice balance.
Refunds cannot exceed the available refundable balance.

Patient and visit references are validated when invoices
are created. Permanent cross-module referential integrity
is not yet implemented.

## 7. Expense Workflow

Draft
-> Pending approval
-> Approved
-> Paid
-> Reversed (when required)

Pending expenses may also be rejected.

Expense approval requires the appropriate admin role.

Expense payment records an operator-confirmed payment.
It does not initiate an external bank or payment transfer.

## 8. Financial Ledger

Transactions are append-only financial records.

Financial movements:

- Income increases account balance.
- Refund decreases account balance.
- Expense decreases account balance.
- Reversal offsets the referenced original transaction.

Account balance is calculated from opening balance
and signed ledger movements.

Historical ledger records must not be edited or deleted.

Reports represent recorded financial movements,
not necessarily accrual-based profit or audited statements.

## 9. Idempotency

Payment retries must reuse the original payment_id.

Refund retries must reuse the original refund_id.

Expense creation supports an optional UUID
Idempotency-Key HTTP header.

Identical valid retries must not create duplicate
financial records or ledger entries.

Conflicting reuse of identifiers is rejected.

## 10. Database Setup

Use the project-approved Python environment,
PostgreSQL configuration and environment variables.

Before applying Accounting RLS migrations, provision
the restricted hms_app database role.

See:

ACCOUNTING_DATABASE_ROLE_SETUP.md

Bootstrap script:

scripts/bootstrap_hms_app_role.sql

Run the bootstrap procedure using an authorized
database administrator.

Never use the database superuser as the production
application login.

After configuration:

    python manage.py migrate
    python manage.py check

Do not modify shared authentication settings without
coordination with the Core development team.

## 11. Testing

Default configuration:

    python manage.py test apps.accounting -v 1

Integrated sandbox configuration:

    python manage.py test apps.accounting --settings=hms.settings_sandbox -v 1

End-to-end financial workflow:

    python manage.py test apps.accounting.test_end_to_end -v 2

Migration consistency:

    python manage.py makemigrations --check --dry-run

Verified development checkpoint: 743de4c

Validation results:

- Default: 345 passed, 10 skipped.
- Sandbox: 355 passed, zero failures.
- Accounting migrations: 20.
- Accounting database indexes: 46.
- RLS and FORCE RLS enabled on all 9 Accounting tables.
- Seven financial protection triggers enabled.

The end-to-end test verifies a complete Accounting
workflow, including payments, refunds, expense approval,
ledger, balances, reports, dashboard and tenant isolation.

## 12. Team Integration Requirements

### Core

- Confirm shared authentication configuration.
- Confirm the Accounting role mapping.
- Provision authorized Accounting memberships.
- Confirm department identity mapping.
- Confirm single-hospital versus multi-hospital membership policy.

### Patients

- Patient and visit references are validated at invoice creation.
- Permanent reference protection requires coordination.

### Diagnostic

Pending requirements:

- Patient and visit relationship on diagnostic orders.
- Trusted server-controlled price at order.
- Billable status rules.
- Department mapping.
- Protection of billed source records.

### Clinic

Pending requirements:

- Consultation fee snapshot policy.
- Follow-up fee rules.
- Appointment billing eligibility.
- DoctorDepartment to Core Department mapping.

### Pharmacy

Pending requirements:

- Trusted sale completion workflow.
- Stock deduction consistency.
- Sale and item discount handling.
- Invoice synchronization.
- Patient and prescription ownership validation.

### Other Billing Sources

Blood bank and emergency billing require confirmed
source models and integration contracts.

Invoice void and source rebilling policy must be agreed
before enabling automated source-based billing.

## 13. Production Security Requirements

Before production deployment:

- Use a restricted non-superuser application login.
- Review database role membership and SET ROLE permissions.
- Use a least-privilege owner for SECURITY DEFINER functions.
- Verify patient validation function privileges.
- Preserve RLS and financial protection triggers.
- Protect trusted database tenant context.
- Configure HTTPS, CSRF and session security.
- Establish database backup and recovery procedures.

The local development database uses an admin superuser.
The patient validation function is also owned by admin.
These are outstanding production configuration requirements.

## 14. Performance Recommendations

The existing index inventory has been reviewed.

Potential composite indexes:

- transactions: hospital_id, transaction_date, id
- invoices: hospital_id, issued_at, id
- expenses: hospital_id, expense_date, id
- expenses: hospital_id, status
- invoices: hospital_id, status

Benchmark realistic workloads before adding indexes.

No production-scale performance claim has been established.

## 15. Delivery Scope

The standalone Accounting backend and its tested Core
and Patient integration paths are implemented.

The module is ready for team review.

Automated Diagnostic, Clinic and Pharmacy billing,
production security validation, realistic load testing,
frontend testing and full HMS integration testing
remain outstanding.

This document does not certify production readiness.

## 16. Cross-Department Test Cleanup

Accounting protects its financial ledger against TRUNCATE.

Django TransactionTestCase uses database flushing during
test teardown. This can conflict with ledger protection.

A reusable test-only utility is available:

    apps.accounting._test_ledger_cleanup.LedgerSafeCleanupMixin

Use this mixin before TransactionTestCase in the
test class inheritance order.

The helper verifies the test database identity,
temporarily disables only the ledger TRUNCATE trigger,
performs cleanup, and restores trigger protection
within a database transaction.

Verification against develop e66b571:

- Accounting: 355 passed.
- Core: 39 passed.
- Patients: 22 passed.
- Doctors: 6 passed.
- Diagnostic: 44 passed, 1 skipped.
- Original develop Clinic: 58 passed.
- Integrated Clinic cleanup adapter: 2 passed.

The original integrated Clinic suite requires
team-approved test class adaptation.

Hospitals and Pharmacy had no discovered tests.

Production migrations and security triggers are unchanged.

Legacy database migration history remains incompatible
with the new Core authentication model and requires
a coordinated database migration strategy.

## Common Departmental Billing Foundation

### Supported internal billing adapters

- Clinic: completed OPD appointment and doctor consultation fee.
- Diagnostic: verified test order item and recorded price.
- Pharmacy: completed patient-linked medicine sale.

### Validation and financial integrity

- Hospital, patient, visit and department matching.
- Active Accounting membership and Core employee authorization.
- Draft invoice enforcement.
- Duplicate source billing prevention.
- Centralized invoice total calculation.
- Atomic pharmacy sale billing and rollback.

### Verification results

| Test suite | Result |
|---|---|
| Accounting regression | 382/382 passed |
| Diagnostic regression | 44 passed, 1 skipped |
| Clinic regression with test-only cleanup adapter | 58/58 passed |
| Diagnostic security bridge prototype | 7/7 passed |
| Diagnostic least-privilege prototype | 9/9 passed |
| Clinic and Pharmacy security prototype | 17/17 passed |
| Common billing HTTP prototype | 45/45 passed |
| Concurrent billing prototype | 6/6 passed |

These results are from separate review test runs.
Some test cases overlap between suites.

### Deployment limitations

The departmental adapters are internal services.
The common billing HTTP endpoint is not enabled in production.

Restricted-role source validation functions, function ownership,
database permissions and departmental billing policies require
team approval before production deployment.

Historical consultation fees, follow-up fees, pharmacy discounts,
source lifecycle protection and diagnostic report synchronization
remain pending.

Blood Bank and Emergency integration require their source modules.

Experimental middleware, migration 0021 and security review
prototypes are excluded from this commit.
