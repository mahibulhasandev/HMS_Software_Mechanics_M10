# HMS Software Mechanics M10 — Full System Architecture & Technical Audit

> **Document Classification:** Comprehensive Architecture & Security Audit  
> **Organization:** Software Mechanics · **Institution:** Moulvibazar Polytechnic Institute  
> **Project:** Hospital Management System (HMS) — Multi-Tenant Healthcare Platform  

---

## Audit Metadata

| Attribute | Details |
|---|---|
| **Project Name** | HMS Software Mechanics M10 |
| **Audit Date** | 2026-12-01 |
| **Audit Type** | Strict Read-Only Architecture, Security, Database, API, Frontend & QA Audit |
| **Git Branch / HEAD** | `admin` (`2221275`) |
| **Backend Stack** | Python `3.14.10` · Django `6.1.2` · Django REST Framework `3.18.3` · `django-filter 26.2` · `psycopg 3.3.9` |
| **Database** | PostgreSQL `16-alpine` (`docker-compose.yml`) |
| **Frontend Stack** | React `18.3.1` · TypeScript `5.6.3` · Vite `6.4.6` · Tailwind CSS `3.4.15` · React Router `6.28.0` |
| **Audit Scope** | `apps/`, `hms/`, `frontend/admin-panel/`, `docker-compose.yml`, `requirements.txt`, migrations, tests, and `docs/reports/` |

---

## Table of Contents

- [1. Executive Summary](#1-executive-summary)
- [2. Verified Project Structure & Tooling](#2-verified-project-structure--tooling)
- [3. System & Deployment Architecture](#3-system--deployment-architecture)
- [4. Multi-Tenant Security & Authentication Architecture](#4-multi-tenant-security--authentication-architecture)
- [5. Database Architecture & Entity Relationship Diagram (ERD)](#5-database-architecture--entity-relationship-diagram-erd)
- [6. Module-by-Module Technical Documentation](#6-module-by-module-technical-documentation)
- [7. Cross-Department Integration & Business Workflows](#7-cross-department-integration--business-workflows)
- [8. React Admin Panel (`frontend/admin-panel/`)](#8-react-admin-panel-frontendadmin-panel)
- [9. Django Admin Assessment](#9-django-admin-assessment)
- [10. Complete API Inventory](#10-complete-api-inventory)
- [11. Security Audit Findings](#11-security-audit-findings)
- [12. Testing & Quality Assurance](#12-testing--quality-assurance)
- [13. Development vs. Production Readiness](#13-development-vs-production-readiness)
- [14. Recommended Development Roadmap](#14-recommended-development-roadmap)
- [15. Final Verdict & Classification](#15-final-verdict--classification)

---

## 1. Executive Summary

HMS Software Mechanics M10 is a **multi-hospital (multi-tenant) Hospital Management System** built on **Django 6.1.2 / Django REST Framework 3.18.3 / PostgreSQL 16** with a **React 18 / TypeScript / Vite / Tailwind CSS** Admin Panel (`frontend/admin-panel/`).

| Domain Area | Maturity | Summary |
|---|---|---|
| **Core, Hospitals, Doctors, Patients, Clinic** | ✅ Implemented | Complete models, serializers, ViewSets, **RBAC**, application-level tenant isolation, and **177 passing tests**. |
| **Pharmacy & Diagnostic** | ✅ Implemented | Atomic **dispensing**, **stock ledger**, **test orders**, **report verification**, and **invoice-gated release** (**54 passing tests**, 1 skipped). |
| **Accounting (`apps.accounting`)** | ⚠️ Partial / 🔴 Critical | Models and `0001_initial.py` exist, but **APIs, services, admin, PostgreSQL RLS policies, and append-only triggers are missing** (8/9 tests fail/error). |
| **Nurse, Management Service, Blood Bank** | ❌ Missing | No standalone Django apps exist; only `EmployeeRole` enum values (`nurse`, `blood_bank_staff`) and `InvoiceItem.blood_issue_id` exist. |
| **React Admin Panel** | ⚠️ Partial | Platform & Hospital Dashboards + **Hospital Management** (`/platform/hospitals/*`) are implemented in **demo mock mode**; **17 sub-routes are placeholders** and **login/auth integration is absent**. |

> [!CAUTION]
> **Production Readiness Verdict: NOT Production-Ready.**  
> `hms/settings.py` runs with `DEBUG = True`, a hardcoded `SECRET_KEY`, `ALLOWED_HOSTS = []`, no DRF global `DEFAULT_AUTHENTICATION_CLASSES` / `DEFAULT_PERMISSION_CLASSES`, missing **Accounting RLS/triggers**, and an unauthenticated React frontend.

---

## 2. Verified Project Structure & Tooling

```text
HMS_Software_Mechanics_M10/
├── apps/
│   ├── accounting/          # 8 models, 0001_initial.py, failing RLS/trigger tests; views/admin stubs
│   ├── clinic/              # 6 OPD models, serializers, permissions, views, urls, admin, 6 test files (no __init__.py)
│   ├── core/                # User, EmailOrPhoneBackend, Department, Employee, auth & RBAC APIs, 3 test files
│   ├── diagnostic/          # 8 models, services, signals (unwired), permissions, views, urls, admin, tests.py
│   ├── doctors/             # DoctorDepartment, DoctorSpecialization, Doctor, serializer, permissions, ViewSet, urls
│   ├── hospitals/           # Hospital, PlatformHospitalViewSet, HospitalProfileView, urls (has init.py typo)
│   ├── patients/            # Patient, PatientVisit, permissions, ViewSets, urls, admin, 2 test files
│   └── pharmacy/            # 10 models, atomic dispense service, 5 ViewSets, urls, admin, tests
├── docs/reports/            # Progress, Clinic, Accounting RLS, and Architecture audit reports
├── frontend/admin-panel/    # React 18 + TS + Vite 6 + Tailwind 3.4 Admin Panel (dist/ built)
├── hms/                     # settings.py, settings_sandbox.py, urls.py, urls_sandbox.py, wsgi.py, asgi.py
├── postman/                 # HMS_Diagnostic.postman_collection.json
├── docker-compose.yml       # PostgreSQL 16-alpine container only
├── requirements.txt         # 8 Python packages (Django 6.1.2, DRF 3.18.3, django-filter 26.2, psycopg 3.3.9)
└── manage.py
```

> [!WARNING]
> **Package & Hygiene Inconsistencies Detected:**  
> - `apps/`, `apps/clinic/`, and `apps/hospitals/` lack `__init__.py` (`apps/hospitals/init.py` is a typo), making them PEP 420 namespace packages and causing multi-label `manage.py test apps.core apps.doctors` discovery to fail with `ImportError`.  
> - `hms/settings_sandbox.py` and `hms/urls_sandbox.py` are legacy validation files that omit `hospitals`, `doctors`, and `pharmacy` URLs.  
> - Legacy database dumps (`mydatabase_backup.sql`, `hms_backup.dump`, `hms_roles_backup.sql`) and an empty `test_db.sqlite3` reside in the repository root.

---

## 3. System & Deployment Architecture

### 3.1 Overall System Architecture

```mermaid
flowchart LR
    subgraph Client["Client Layer"]
        Browser["Admin Browser (:3000)"]
        Postman["API Clients / Postman"]
    end

    subgraph Frontend["React Admin Panel (Vite Dev Server)"]
        SPA["React 18 + TypeScript SPA"]
        Proxy["Vite Proxy (/api -> 127.0.0.1:8000)"]
    end

    subgraph Backend["Django 6.1.2 + DRF 3.18.3 (:8000)"]
        Core["apps.core (Auth, Dept, Employee)"]
        Hosp["apps.hospitals"]
        Doc["apps.doctors"]
        Pat["apps.patients"]
        Clin["apps.clinic (OPD)"]
        Pharm["apps.pharmacy"]
        Diag["apps.diagnostic"]
        Acct["apps.accounting (Models only)"]
    end

    DB[("PostgreSQL 16-alpine (:5432)")]

    Browser --> SPA --> Proxy
    Proxy --> Core & Hosp & Doc & Pat & Clin & Pharm & Diag
    Postman --> Core & Hosp & Doc & Pat & Clin & Pharm & Diag
    Core & Hosp & Doc & Pat & Clin & Pharm & Diag & Acct --> DB
```

**Explanation:** The browser loads the React SPA from Vite (`:3000`), which forwards `/api/*` requests same-origin to Django (`:8000`) via `vite.config.ts`. Django enforces **SessionAuthentication**, **RBAC permissions**, and **hospital tenant scoping** before reading or writing to PostgreSQL 16.

### 3.2 Frontend ↔ Backend ↔ Database Request Architecture

```mermaid
flowchart TB
    UI["React UI Components (HospitalListPage, HospitalForm)"] --> Service["Service Layer (hospitalService.ts)"]
    Service -->|"VITE_USE_MOCK_HOSPITALS != false"| Mock["In-Memory Mock Store (hospitalMockData.ts)"]
    Service -->|"VITE_USE_MOCK_HOSPITALS == false"| Fetch["Fetch API (credentials: include + X-CSRFToken)"]
    Fetch --> ViteProxy["Vite /api Proxy (changeOrigin: true)"]
    ViteProxy --> DjangoMW["Django Middleware (Session + CsrfViewMiddleware + Auth)"]
    DjangoMW --> DRF["DRF ViewSet + Permission + Serializer"]
    DRF --> ORM["Django ORM (select_related / select_for_update)"]
    ORM --> PG[("PostgreSQL 16 (mydatabase)")]
```

**Explanation:** All frontend data access is isolated behind `hospitalService.ts`. By default, the UI runs against `hospitalMockData.ts` so screens operate without an active Django session. Switching `VITE_USE_MOCK_HOSPITALS=false` routes `fetch` calls through Vite's same-origin proxy to Django's middleware, DRF ViewSets, and PostgreSQL.

### 3.3 Development vs. Production Deployment Architecture

```mermaid
flowchart LR
    subgraph Dev["Current Development Setup (Verified)"]
        DevFE["Vite Dev Server (:3000)"] -->|"/api proxy"| DevBE["Django runserver (:8000)"]
        DevBE -->|"admin (SUPERUSER)"| DevPG[("Docker postgres:16-alpine (:5432)")]
    end

    subgraph Prod["Target Production Architecture (Missing / Proposed)"]
        ProdNginx["Nginx (TLS + Static/SPA + /api)"] --> ProdWS["Gunicorn / Uvicorn Workers"]
        ProdWS -->|"hms_app (NOBYPASSRLS)"| ProdPG[("Managed PostgreSQL 16 + RLS")]
    end
```

**Explanation:** Currently (`docker-compose.yml`), **only** `postgres:16-alpine` runs in Docker; Django runs via `runserver` and React via Vite dev server. There is **no `Dockerfile`**, **no Gunicorn/Uvicorn config**, and **no Nginx reverse proxy** for production.

---

## 4. Multi-Tenant Security & Authentication Architecture

### 4.1 Authentication & Authorization Flow

```mermaid
sequenceDiagram
    participant U as User (Browser)
    participant FE as React SPA (Proposed Auth)
    participant Auth as LoginView / UserProfileView
    participant Perm as DRF Tenant Permission
    participant DB as PostgreSQL (core_user / employees)

    U->>FE: Enter identifier (email/phone) + password
    FE->>Auth: POST /api/auth/login/
    Auth->>DB: EmailOrPhoneBackend.authenticate()
    alt Invalid or is_active=False
        Auth-->>FE: 400 Bad Request
    else Valid User
        Auth-->>FE: 200 OK + sessionid cookie + {user, employments}
    end
    U->>FE: Select Hospital -> Send X-Hospital-ID
    FE->>Perm: API Request + sessionid + X-Hospital-ID
    Perm->>DB: Verify Employee(user, hospital_id, APPROVED, ACTIVE)
    alt Unauthorized / Cross-Tenant
        Perm-->>FE: 403 Forbidden
    else Authorized
        Perm-->>DB: Queryset filtered by hospital_id
        DB-->>FE: 200 OK (Tenant-isolated data)
    end
```

**Explanation:** Users authenticate via `POST /api/auth/login/` using email or phone (`EmailOrPhoneBackend`), receiving a Django session cookie (`sessionid`). For hospital-scoped APIs, clients pass `X-Hospital-ID`, and DRF permission classes verify that the user holds an **approved** and **active** `Employee` contract in that exact hospital before filtering querysets.

> [!NOTE]
> **Verified Auth Gaps for React SPA Integration:**  
> 1. **Missing `is_superuser`:** `UserProfileSerializer` (`apps/core/serializers.py:61-76`) does not include `is_superuser`, preventing `/api/auth/me/` from distinguishing a Platform Super Admin from a staff user with zero employments.  
> 2. **Anonymous Login CSRF & No Bootstrap Endpoint:** DRF `APIView.as_view()` applies `csrf_exempt`, and `SessionAuthentication.authenticate()` skips `enforce_csrf` when `user.is_active` is `False` (`AnonymousUser`). Thus anonymous `POST /api/auth/login/` bypasses CSRF, and no `GET /api/auth/csrf/` endpoint exists to seed `csrftoken` for subsequent `POST`/`PATCH` calls.

### 4.2 Multi-Hospital Tenant Isolation Flow

```mermaid
flowchart TD
    Req["Incoming API Request"] --> Auth{"Authenticated & is_active?"}
    Auth -->|"No"| Deny403["403 Forbidden"]
    Auth -->|"Yes"| Super{"is_superuser == True?"}
    Super -->|"Yes (Platform Endpoint)"| AllowPlat["Allow Global Access"]
    Super -->|"Yes (Doctor Endpoint)"| NeedHdr["Require valid X-Hospital-ID"]
    Super -->|"No"| Resolve["Resolve hospital_id (X-Hospital-ID / ?hospital= / body)"]
    Resolve -->|"Missing or Invalid UUID"| DenyCtx["403 / 400 Rejected"]
    Resolve -->|"Valid UUID"| EmpCheck{"Active + Approved Employee in hospital_id?"}
    EmpCheck -->|"No (Wrong Hospital / Pending / Suspended)"| Deny403
    EmpCheck -->|"Yes"| RoleCheck{"Employee.role in allowed_roles?"}
    RoleCheck -->|"No"| Deny403
    RoleCheck -->|"Yes"| Scope["Filter Queryset & Validate Serializer Relations by hospital_id"]
```

**Explanation:** Tenant isolation is enforced at **four application layers**: (1) request context resolution (`X-Hospital-ID`), (2) `Employee` membership & role checks in `has_permission`/`has_object_permission`, (3) `get_queryset().filter(hospital_id=...)`, and (4) serializer/`model.clean()` cross-hospital foreign-key validation. **Database-level PostgreSQL RLS is NOT active in current migrations.**

---

## 5. Database Architecture & Entity Relationship Diagram (ERD)

```mermaid
erDiagram
    Hospital ||--o{ Department : "owns"
    Hospital ||--o{ Employee : "employs"
    User ||--o{ Employee : "holds_contracts"
    Department ||--o{ Employee : "assigns"
    Hospital ||--o{ Doctor : "registers"
    Employee |o--o| Doctor : "optional_1to1"
    Hospital ||--o{ Patient : "registers"
    Patient ||--o{ PatientVisit : "has_visits"
    Doctor ||--o{ DoctorSchedule : "defines"
    Patient ||--o{ Appointment : "books"
    Doctor ||--o{ Appointment : "assigned_to"
    PatientVisit |o--o| Appointment : "linked_1to1"
    PatientVisit ||--o{ Consultation : "creates"
    Appointment |o--o| Consultation : "linked_1to1"
    Consultation ||--o{ Diagnosis : "records"
    Consultation ||--o{ Prescription : "issues"
    Prescription ||--o{ PrescriptionItem : "contains"
    Medicine ||--o{ MedicineBatch : "stocked_in"
    Prescription |o--o{ MedicineSale : "dispensed_via"
    Patient |o--o{ MedicineSale : "purchases"
    MedicineSale ||--o{ MedicineSaleItem : "line_items"
    MedicineBatch ||--o{ StockTransaction : "ledger_moves"
    Patient |o--o{ TestOrder : "ordered_for"
    Prescription |o--o{ TestOrder : "internal_rx"
    TestOrder ||--o{ TestOrderItem : "tests"
    TestOrderItem ||--o{ TestResult : "results"
    TestOrder ||--o| DiagnosticReport : "generates"
    Invoice ||--o{ InvoiceItem : "billed_lines"
    Invoice ||--o{ Payment : "settled_by"
    Account ||--o{ Transaction : "ledger_entries"
```

**Explanation:** `Hospital` is the central tenant root. `User` connects to `Hospital` via `Employee` (supporting multi-hospital employment via `UniqueConstraint(["hospital", "user"])`). Clinical workflows flow from `Patient` → `PatientVisit`/`Appointment` → `Consultation` → `Prescription` / `TestOrder`, linking into `Pharmacy` (`MedicineSale`) and `Diagnostic` (`DiagnosticReport`).

> [!WARNING]
> **Schema Integrity Observations:**  
> - `apps.diagnostic` and `apps.accounting` store `hospital_id` as a plain `UUIDField` instead of a `ForeignKey("hospitals.Hospital")`.  
> - `apps.accounting` sets `db_constraint=False` on all its ForeignKeys (`InvoiceItem.invoice`, `Payment.invoice`, `Transaction.*`) and lacks `created_at`/`updated_at` and `clean()`.  
> - `PrescriptionItem.medicine_id` (`apps/clinic/models.py:369`) and `InvoiceItem.*_id` (`apps/accounting/models.py:198-211`) are unlinked UUID references validated at the application/serializer layer rather than via SQL FKs.

---

## 6. Module-by-Module Technical Documentation

### 6.1 Core (`apps.core`) — ✅ Implemented

- **Module Purpose:** Central identity (`User`), multi-hospital employment (`Employee`), enterprise `Department`s, session authentication, and shared RBAC permissions.
- **Current Implementation:** Fully implemented across `models.py`, `backends.py`, `serializers.py`, `views.py`, `permissions.py`, `urls.py`, and `admin.py`.
- **Models & Relationships:**
  - `User` (`AbstractBaseUser, PermissionsMixin`, UUID PK, `USERNAME_FIELD = "email"`, email/phone check constraint).
  - `Department` (FK `Hospital` `PROTECT`, `UniqueConstraint(["hospital", "name"])`, 7 `DepartmentType` choices).
  - `Employee` (FK `User`, FK `Hospital`, nullable FK `Department`, self-FK `approved_by`, `UniqueConstraint(["hospital", "user"])`, `UniqueConstraint(["hospital", "employee_id"])`, 9 `EmployeeRole`s, `EmploymentStatus`, `ApprovalStatus`).
- **Available APIs:** `/api/auth/login/`, `/api/auth/logout/`, `/api/auth/me/`, `/api/auth/password/change/`, `/api/auth/password/reset/request/`, `/api/auth/password/reset/confirm/`, `/api/departments/`, `/api/employees/` (+ `/register/`, `/approve/`, `/reject/`, `/status/`).
- **Security & Permissions:** `EmailOrPhoneBackend` (timing-safe dummy hash), self-approval & cross-hospital approval blocked, `IsHospitalStaff`, `IsHospitalAdmin`, `IsHospitalAdminOrReadOnlyStaff`, `HasRolePermission`. *(Note: `IsHospitalStaff`/`IsHospitalAdmin` allow any-hospital fallback when `X-Hospital-ID` is omitted.)*
- **Test Status:** **39/39 Passed** (`tests.py`, `test_api.py`, `test_security.py`).
- **Missing Features:** `GET /api/auth/csrf/` bootstrap endpoint; `is_superuser` in `UserProfileSerializer`.
- **Dependencies:** Depends on `apps.hospitals` (FK); `apps/core/admin.py` imports `get_employee_model_and_enums` from `apps.patients.permissions`.

---

### 6.2 Hospitals (`apps.hospitals`) — ✅ Implemented

- **Module Purpose:** Platform-level hospital tenant lifecycle management and hospital-admin self-profile administration.
- **Current Implementation:** Complete `PlatformHospitalViewSet` and `HospitalProfileView` (GET/PATCH/PUT) with tenant-scoped Django Admin.
- **Models & Relationships:** `Hospital` (`id` UUID, `registration_number` unique nullable, `name`, `address`, `phone`, `email`, `status` [`active`, `inactive`, `suspended`], `timezone`, `created_at`, `updated_at`).
- **Available APIs:** `/api/platform/hospitals/` (CRUD + `POST /activate/`, `POST /suspend/`), `/api/admin/hospital-profile/` (`GET`, `PATCH`, `PUT`).
- **Security & Permissions:** `IsPlatformSuperAdmin` (`is_authenticated && is_active && is_superuser`; rejects `is_staff` alone); `IsHospitalAdminUser` enforces active, approved `hospital_admin` membership and `HospitalProfileSerializer` locks `id`, `registration_number`, `status`, `created_at`, `updated_at`.
- **Test Status:** **13/13 Passed** (`apps/hospitals/tests.py`).
- **Missing Features:** `apps/hospitals/init.py` typo should be replaced by `__init__.py`.
- **Dependencies:** Imports `get_active_employee_for_hospital` (`apps.patients.permissions`) and `get_hospital_id_from_request` (`apps.clinic.permissions`).

---

### 6.3 Doctors (`apps.doctors`) — ✅ Implemented

- **Module Purpose:** Hospital-scoped doctor profiles, clinical departments, specializations, consultation fees, and optional `Employee` linkage.
- **Current Implementation:** Complete models, `DoctorSerializer` (with `full_clean()`), `IsDoctorTenantPermission`, `DoctorViewSet`, `urls.py`, and `admin.py`.
- **Models & Relationships:** `DoctorDepartment` (FK `Hospital`), `DoctorSpecialization` (FK `Hospital`, FK `DoctorDepartment`), `Doctor` (FK `Hospital`, FK `DoctorDepartment`, nullable FK `DoctorSpecialization`, nullable `OneToOneField(Employee)`, `UniqueConstraint(["hospital", "doctor_code"])`).
- **Available APIs:** `/api/doctors/` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`).
- **Security & Permissions:** `IsDoctorTenantPermission` requires valid `X-Hospital-ID` even for superusers, verifies exact `Employee` membership for reads and `hospital_admin` for writes, and scopes `get_queryset()` by verified `resolved_hospital_id`.
- **Test Status:** **30/30 Passed** (`apps/doctors/tests.py` — 6 model integration + 24 API security tests).
- **Missing Features:** No API endpoints for `DoctorDepartment` or `DoctorSpecialization` CRUD (Django Admin only).
- **Dependencies:** `apps.hospitals`, `apps.core`, `apps.patients.permissions`, `apps.clinic.permissions`.

---

### 6.4 Patients (`apps.patients`) — ✅ Implemented

- **Module Purpose:** Patient registration, demographics, and outpatient/emergency visit tracking (`PatientVisit`).
- **Current Implementation:** Complete models, serializers, `IsHospitalStaffForPatient`, `PatientViewSet`, `PatientVisitViewSet`, `urls.py`, and `admin.py`.
- **Models & Relationships:** `Patient` (FK `Hospital`, `UniqueConstraint(["hospital", "patient_number"])`, `UniqueConstraint(["hospital", "id"])`), `PatientVisit` (FK `Hospital`, FK `Patient`, `UniqueConstraint(["hospital", "visit_number"])`).
- **Available APIs:** `/api/patients/`, `/api/patient-visits/`.
- **Security & Permissions:** `IsHospitalStaffForPatient` allows `hospital_admin`, `doctor`, `nurse`, `receptionist` for reads/patient edits; excludes `receptionist` from `PatientVisit` updates; restricts `DELETE` to `hospital_admin`; catches `ProtectedError` on delete.
- **Test Status:** **22/22 Passed** (`tests.py` 15, `test_validation.py` 7).
- **Missing Features:** Auto-generation of `visit_number` when `PatientVisit` is created from `Appointment.check_in` (`apps/clinic/views.py:373-379` leaves `visit_number` blank).
- **Dependencies:** `apps.hospitals`, `apps.core`.

---

### 6.5 Clinic / OPD (`apps.clinic`) — ✅ Implemented

- **Module Purpose:** Doctor schedules, slot availability, appointment booking, check-in, clinical consultations, diagnoses, and prescriptions.
- **Current Implementation:** Complete 6-model OPD suite, 7 views/ViewSets, inline Django Admin, and strict state machines.
- **Models & Relationships:** `DoctorSchedule` (FK `Hospital`, `Doctor`), `Appointment` (FK `Hospital`, `Patient`, `Doctor`, `OneToOneField(PatientVisit)`), `Consultation` (FK `Hospital`, `PatientVisit`, `Doctor`, `OneToOneField(Appointment)`), `Diagnosis` (FK `Hospital`, `Consultation`), `Prescription` (FK `Hospital`, `Consultation`), `PrescriptionItem` (FK `Hospital`, `Prescription`, `medicine_id` UUID).
- **Available APIs:** `/api/clinic/schedules/`, `/api/clinic/appointments/` (+ `/check-in/`), `/api/clinic/doctors/<id>/available-slots/`, `/api/clinic/consultations/` (+ `/complete/`), `/api/clinic/diagnoses/`, `/api/clinic/prescriptions/`, `/api/clinic/prescription-items/`.
- **Security & Permissions:** `BaseHospitalScopedPermission` (`IsClinicStaff`, `IsClinicalOrPharmacyStaff`) requires `X-Hospital-ID`; Receptionists are blocked (`403`) from consultations, diagnoses, and prescriptions; completed consultations lock edits/deletes.
- **Test Status:** **73/73 Passed** across 6 test files (including concurrency `TransactionTestCase` and Admin autocomplete isolation tests).
- **Missing Features:** `apps/clinic/__init__.py` is missing; `IsClinicalOrPharmacyStaff` lacks a dedicated unit test class in `tests.py` (tested via `test_prescription.py`).
- **Dependencies:** `apps.hospitals`, `apps.core`, `apps.doctors`, `apps.patients`, `apps.pharmacy` (dynamic `Medicine` lookup).

---

### 6.6 Pharmacy (`apps.pharmacy`) — ✅ Implemented

- **Module Purpose:** Medicine catalog, batch inventory with expiry tracking, prescription dispensing, sales, and stock ledger movements.
- **Current Implementation:** 10 models, atomic `dispense_prescription` service, 5 ViewSets, `urls.py`, and `admin.py`.
- **Models & Relationships:** `MedicineCategory`, `Manufacturer`, `Supplier`, `Medicine`, `MedicineBatch` (`CheckConstraint(quantity_available <= quantity_received)`), `Purchase`, `PurchaseItem`, `MedicineSale` (FK `Patient`, FK `clinic.Prescription`, `invoice_id` UUID), `MedicineSaleItem` (FK `MedicineSale`, FK `MedicineBatch`, FK `clinic.PrescriptionItem`), `StockTransaction`.
- **Available APIs:** `/api/pharmacy/medicines/`, `/api/pharmacy/batches/`, `/api/pharmacy/sales/`, `/api/pharmacy/stock-transactions/`, `/api/pharmacy/prescriptions/` (+ `/dispensing-status/`, `/dispense/`).
- **Security & Permissions:** `IsPharmacyStaff` and `IsPharmacistOrAdmin` restrict API access to `hospital_admin` and `pharmacist`. **Gap:** `apps/pharmacy/admin.py` uses unscoped `admin.ModelAdmin` instead of `BaseHospitalScopedAdmin`.
- **Test Status:** **10/10 Passed** (`apps/pharmacy/tests.py`).
- **Missing Features:** APIs/services for `Purchase` receiving, `MedicineCategory`/`Manufacturer`/`Supplier` CRUD, sale returns/cancellations, and automated `apps.accounting` invoice creation.
- **Dependencies:** `apps.hospitals`, `apps.core`, `apps.patients`, `apps.clinic`, `apps.accounting` (UUID placeholder).

---

### 6.7 Diagnostic (`apps.diagnostic`) — ✅ Implemented

- **Module Purpose:** Diagnostic test catalog, internal/external/self test orders, sample collection, lab results, doctor report verification, invoice-gated release, and token-based public report access.
- **Current Implementation:** 8 models, full service layer (`services.py`), 6 ViewSets + `PublicReportAccessView`, `urls.py`, and tenant-scoped `admin.py`.
- **Models & Relationships:** `TestCategory`, `DiagnosticTest`, `TestOrder` (FK `Patient`, `PatientVisit`, `clinic.Prescription`), `TestOrderItem`, `TestResult`, `DiagnosticReport` (`OneToOneField(TestOrder)`), `ReportAccessToken` (SHA-256 `token_hash`), `ReportDelivery`. All use scalar `hospital_id = UUIDField`.
- **Available APIs:** `/api/diagnostic/test-categories/`, `/diagnostic-tests/`, `/test-orders/` (+ `/attach-to-invoice/`, `/patient-history/`), `/test-order-items/` (+ `/collect-sample/`), `/test-results/`, `/diagnostic-reports/` (+ `/submit-for-verification/`, `/verify/`, `/issue-access-token/`, `/revoke-access-tokens/`, `/record-delivery/`), `/report-access/<token>/`.
- **Security & Permissions:** `IsHospitalStaffForDiagnostic` enforces exact role gates per action (`verify`/`issue-access-token` -> Doctor/Admin; `collect_sample` -> Lab Tech/Nurse/Admin; `attach_to_invoice` -> Accountant/Admin).
- **Test Status:** **44 Passed, 1 Skipped** (`45` found in `apps/diagnostic/tests.py`).
- **Missing Features:** `apps/diagnostic/apps.py` does not import `signals.py` (auto-release on `Payment` save is unhooked); `views.py:213` orders `DiagnosticReport` by nonexistent `-created_at`.
- **Dependencies:** `apps.core`, `apps.patients`, `apps.clinic`, `apps.accounting` (direct ORM reads/writes on `Invoice` & `InvoiceItem`).

---

### 6.8 Accounting (`apps.accounting`) — ⚠️ Partial / 🔴 Critical

- **Module Purpose:** Multi-tenant hospital billing, invoices, payments, expenses, and append-only financial ledger.
- **Current Implementation:** `models.py` (8 models with extensive SQL `CheckConstraint`s and partial `UniqueConstraint`s) and `0001_initial.py`. `views.py` and `admin.py` are empty stubs.
- **Models & Relationships:** `Account`, `IncomeCategory`, `ExpenseCategory`, `Invoice`, `InvoiceItem`, `Payment`, `Expense`, `Transaction` (all use `hospital_id = UUIDField` and `db_constraint=False`).
- **Available APIs:** ❌ None (`serializers.py`, `permissions.py`, `urls.py`, `services.py` do not exist).
- **Security & Permissions:** 🔴 Critical gap — PostgreSQL **RLS policies**, **`hms_app` role**, and **append-only ledger triggers** exist only in legacy SQL dumps (`mydatabase_backup.sql`, `hms_roles_backup.sql`), **not** in `apps/accounting/migrations/`.
- **Test Status:** **1 Passed, 3 Failed, 1 Setup Error (5 tests)** (`apps/accounting/tests.py`, `test_rls.py`).
- **Missing Features:** Migrations for RLS & append-only triggers, DRF serializers/ViewSets/URLs/permissions, Admin registrations, and Pharmacy/Clinic billing services.
- **Dependencies:** Referenced directly by `apps.diagnostic.services` and loosely via UUIDs by `apps.pharmacy`.

---

### 6.9 Nurse, Management Service & Blood Bank — ❌ Missing

| Module | Status | Evidence in Codebase |
|---|---|---|
| **Nurse** | ❌ Missing as App | No `apps/nurse/` directory. `EmployeeRole.NURSE` (`apps/core/models.py:202`) and `IsNurse` (`apps/clinic/permissions.py:124`) grant Nurses permissions in Patients, Clinic, and Diagnostic. |
| **Management Service** | ❌ Missing | No `apps/management/` directory or references anywhere in `INSTALLED_APPS` or `hms/urls.py`. |
| **Blood Bank** | ❌ Missing | No `apps/blood_bank/` directory. Only `EmployeeRole.BLOOD_BANK_STAFF` (`apps/core/models.py:207`) and `InvoiceItem.blood_issue_id` (`apps/accounting/models.py:207`) exist as placeholders. |

---

## 7. Cross-Department Integration & Business Workflows

### 7.1 Department Integration Map

```mermaid
flowchart LR
    Core["Core (User, Employee, RBAC)"] --> Hosp["Hospitals"]
    Core --> Doc["Doctors"]
    Core --> Pat["Patients"]
    Core --> Clin["Clinic (OPD)"]
    Core --> Pharm["Pharmacy"]
    Core --> Diag["Diagnostic"]
    Doc --> Clin
    Pat --> Clin
    Clin <-->|"medicine_id UUID / Prescription FK"| Pharm
    Clin -->|"internal_prescription FK"| Diag
    Pat -->|"Patient / Visit FK"| Diag
    Diag <-->|"ORM Invoice + InvoiceItem"| Acct["Accounting (Schema only)"]
    Pharm -.->|"invoice_id UUID (unwired)"| Acct
```

**Explanation:** `Core` supplies identity and `Employee` membership to all active clinical apps. `Clinic` integrates tightly with `Doctors`, `Patients`, `Pharmacy`, and `Diagnostic`, while `Diagnostic` integrates directly with `Accounting` ORM models (`Invoice`, `InvoiceItem`).

### 7.2 Clinic OPD Workflow

```mermaid
flowchart LR
    Book["1. Receptionist: POST /api/clinic/appointments/ (atomic slot lock)"] --> CheckIn["2. Receptionist: POST .../check-in/ (creates PatientVisit)"]
    CheckIn --> Consult["3. Doctor: POST /api/clinic/consultations/ (Visit -> IN_PROGRESS)"]
    Consult --> Notes["4. Doctor: Add Diagnoses & Prescriptions"]
    Notes --> Complete["5. Doctor: POST .../complete/ (Locks records, Status -> COMPLETED)"]
```

**Explanation:** `AppointmentViewSet` prevents double-booking using `transaction.atomic()` + `select_for_update()`. Check-in atomically creates `PatientVisit`, consultation start sets the visit to `IN_PROGRESS`, and completion locks edits to clinical records.

### 7.3 Pharmacy Prescription Dispensing Workflow

```mermaid
sequenceDiagram
    participant Ph as Pharmacist
    participant API as PharmacyPrescriptionViewSet
    participant Svc as dispense_prescription (atomic)
    participant DB as PostgreSQL

    Ph->>API: POST /api/pharmacy/prescriptions/dispense/
    API->>Svc: Validate hospital, role, DispenseRequestSerializer
    Svc->>DB: Check prescription.is_completed & hospital match
    Svc->>DB: select_for_update() on MedicineBatch rows
    Svc->>Svc: Reject expired, mismatched, or over-dispensed qty
    Svc->>DB: Create MedicineSale + MedicineSaleItem
    Svc->>DB: Deduct batch.quantity_available & log StockTransaction (-qty)
    Svc-->>API: 201 Created (MedicineSaleSerializer)
```

**Explanation:** Pharmacy can dispense **only** completed clinic prescriptions (`prescription.is_completed == True`). Batches are row-locked (`select_for_update`) to prevent concurrent stock race conditions, and every deduction writes an immutable `StockTransaction`.

### 7.4 Diagnostic & Accounting Integration Workflow

```mermaid
flowchart LR
    Order["TestOrder (internal / external / self)"] --> Attach["POST .../attach-to-invoice/ -> Creates Accounting InvoiceItem"]
    Order --> Sample["Lab Tech: POST .../collect-sample/ -> SAMPLE_COLLECTED"]
    Sample --> Result["Lab Tech: POST /test-results/ -> PROCESSING"]
    Result --> Verify["Doctor/Admin: POST .../verify/ -> VERIFIED"]
    Attach --> Paid{"Accounting Invoice PAID & amount_paid >= total?"}
    Verify --> Paid
    Paid -->|"Yes"| Release["Report released_at set + Items COMPLETED"]
    Release --> Token["issue-access-token -> PublicReportAccessView"]
    Paid -->|"No / Voided"| Hold["Report withheld / Tokens revoked"]
```

**Explanation:** Diagnostic orders attach directly to `accounting.Invoice` rows via `InvoiceItem.test_order_item_id`. Even after a doctor verifies a report, `sync_report_release_for_order` withholds `released_at` (and public token access) until the linked invoice is fully paid.

---

## 8. React Admin Panel (`frontend/admin-panel/`)

- **Implemented Screens:**
  - `PlatformDashboard.tsx` (`/platform`) and `HospitalDashboard.tsx` (`/hospital`) — responsive desktop/mobile UI matching Figma layouts using static `mockData.ts`.
  - **Hospital Management Module** (`/platform/hospitals`, `/new`, `/:id`, `/:id/edit`) — `HospitalListPage`, `HospitalDetailsPage`, `HospitalCreatePage`, `HospitalEditPage`, `HospitalForm`, `ConfirmDialog` (native `<dialog>`), `HospitalStatusBadge`, `DemoModeBadge`. Includes 280ms debounced search, `AbortController` race-condition protection, client-side pagination, and locked protected fields on profile edit.
- **Placeholder Screens (17 Routes):** All other `/platform/*` and `/hospital/*` routes render `<PlaceholderPage />`.
- **API & Auth Readiness:** `vite.config.ts` proxies `/api` → `http://127.0.0.1:8000` (`changeOrigin: true`), and `hospitalService.ts` implements `fetch` calls with `credentials: 'include'` and `X-CSRFToken`, **but defaults to mock mode (`VITE_USE_MOCK_HOSPITALS !== 'false'`)** and has **no login UI, `AuthContext`, route guards, or automated tests**.

---

## 9. Django Admin Assessment

- `django.contrib.admin` is active at `/admin/` (`hms/urls.py:21`).
- `core`, `hospitals`, `doctors`, `patients`, `clinic`, and `diagnostic` extend `BaseHospitalScopedAdmin`, which isolates changelists, FK dropdowns, and `AutocompleteJsonView` by active approved `Employee` (verified by 12 tests in `apps/clinic/test_admin_security.py`).
- `apps/pharmacy/admin.py` uses unscoped `admin.ModelAdmin` (tenant-isolation gap for staff with admin access).
- `apps/accounting/admin.py` is empty.
- **Replacement Readiness:** Django Admin **cannot** be removed yet because Accounting, Pharmacy master data/purchases, and 17 React admin modules do not yet have live React UIs.

---

## 10. Complete API Inventory

| Method | Endpoint | Application | Permission | Purpose | Status |
|---|---|---|---|---|---|
| `POST` | `/api/auth/login/`, `/api/auth/logout/` | `core` | `AllowAny` / `IsAuthenticated` | Session authentication | ✅ Implemented |
| `GET/POST` | `/api/auth/me/`, `/api/auth/password/*` | `core` | `IsAuthenticated` / `AllowAny` | User profile & password reset | ✅ Implemented |
| `CRUD` | `/api/departments/` | `core` | `IsHospitalAdminOrReadOnlyStaff` | Department management | ✅ Implemented |
| `CRUD + POST/PATCH` | `/api/employees/` (+ `/register/`, `/approve/`, `/reject/`, `/status/`) | `core` | `IsAuthenticated` / `IsHospitalAdmin` | Employee onboarding & approval | ✅ Implemented |
| `CRUD + POST` | `/api/platform/hospitals/` (+ `/activate/`, `/suspend/`) | `hospitals` | `IsPlatformSuperAdmin` | Platform hospital lifecycle | ✅ Implemented |
| `GET/PATCH/PUT` | `/api/admin/hospital-profile/` | `hospitals` | `IsHospitalAdminUser` | Hospital Admin self-profile | ✅ Implemented |
| `CRUD` | `/api/doctors/` | `doctors` | `IsDoctorTenantPermission` | Doctor CRUD | ✅ Implemented |
| `CRUD` | `/api/patients/`, `/api/patient-visits/` | `patients` | `IsHospitalStaffForPatient` | Patient & visit CRUD | ✅ Implemented |
| `CRUD + POST/GET` | `/api/clinic/schedules/`, `appointments/` (`/check-in/`), `consultations/` (`/complete/`), `diagnoses/`, `prescriptions/`, `prescription-items/`, `doctors/<id>/available-slots/` | `clinic` | `IsClinicStaff`, `IsClinicalOrPharmacyStaff` | Complete OPD workflow | ✅ Implemented |
| `CRUD / RO + POST` | `/api/pharmacy/medicines/`, `batches/`, `sales/`, `stock-transactions/`, `prescriptions/` (`/dispensing-status/`, `/dispense/`) | `pharmacy` | `IsPharmacyStaff`, `IsPharmacistOrAdmin` | Inventory & dispensing | ✅ Implemented |
| `CRUD + POST/GET` | `/api/diagnostic/test-categories/`, `diagnostic-tests/`, `test-orders/` (`/attach-to-invoice/`, `/patient-history/`), `test-order-items/` (`/collect-sample/`), `test-results/`, `diagnostic-reports/` (`/submit-for-verification/`, `/verify/`, `/issue-access-token/`, `/revoke-access-tokens/`, `/record-delivery/`), `report-access/<token>/` | `diagnostic` | `IsHospitalStaffForDiagnostic` / `AllowAny` (token) | Diagnostic lifecycle & public report | ✅ Implemented |
| — | `/api/accounting/*` | `accounting` | — | Invoices, payments, ledger | ❌ Missing |

---

## 11. Security Audit Findings

| Severity | Finding | Location | Impact |
|---|---|---|---|
| 🔴 **CRITICAL** | **Accounting RLS & Append-Only Triggers Missing** | `apps/accounting/migrations/0001_initial.py:1-250`, `hms/settings.py:99` | Ledger `Transaction` rows can be mutated/deleted; DB-level tenant RLS is absent; DB user `admin` holds `BYPASSRLS`. |
| **HIGH** | **Missing DRF Global Auth & Permission Defaults** | `hms/settings.py:153-159` | Any ViewSet omitting `permission_classes` defaults to `AllowAny` and `BasicAuthentication`. |
| **HIGH** | **Insecure Production Settings** | `hms/settings.py:23-28` | Hardcoded `SECRET_KEY`, `DEBUG = True`, `ALLOWED_HOSTS = []`, no `SECURE` cookie flags. |
| **MEDIUM** | **No CSRF Bootstrap & Anonymous Login CSRF Exemption** | `apps/core/views.py:46-57`, `apps/core/urls.py` | Anonymous `POST /api/auth/login/` bypasses `SessionAuthentication.enforce_csrf`; fresh SPAs lack `csrftoken`. |
| **MEDIUM** | **`IsHospitalStaff` / `IsHospitalAdmin` Any-Hospital Fallback** | `apps/core/permissions.py:43-49, 78-85` | Returns `True` when `X-Hospital-ID` is omitted if user belongs to any hospital. |
| **MEDIUM** | **Unscoped Pharmacy Django Admin** | `apps/pharmacy/admin.py:18-114` | Uses `admin.ModelAdmin` instead of `BaseHospitalScopedAdmin`. |
| **LOW** | **Unwired Diagnostic Signals & Invalid Ordering Field** | `apps/diagnostic/apps.py:1-7`, `views.py:213` | `signals.py` receivers never register; `patient_history` orders `DiagnosticReport` by nonexistent `-created_at`. |
| **LOW** | **SQL Backups & Empty SQLite File in Repo Root** | `mydatabase_backup.sql`, `hms_backup.dump`, `hms_roles_backup.sql` | Exposes schema/role definitions in repository root. |

---

## 12. Testing & Quality Assurance

### 12.1 Executed Test Results (PostgreSQL `test_mydatabase`)

| Module | Found | Passed | Failed | Errors | Skipped | Status |
|---|---|---|---|---|---|---|
| `apps.core` + `apps.clinic` | 112 | 112 | 0 | 0 | 0 | ✅ Pass (`24.35s`) |
| `apps.hospitals` | 13 | 13 | 0 | 0 | 0 | ✅ Pass (`11.94s`) |
| `apps.doctors` | 30 | 30 | 0 | 0 | 0 | ✅ Pass (`2.21s`) |
| `apps.patients` | 22 | 22 | 0 | 0 | 0 | ✅ Pass (`1.59s`) |
| `apps.pharmacy` | 10 | 10 | 0 | 0 | 0 | ✅ Pass (`7.71s`) |
| `apps.diagnostic` | 45 | 44 | 0 | 0 | 1 | ✅ Pass (`33.91s`) |
| `apps.accounting` | 9 | 1 | 3 | 1 (5 tests) | 0 | 🔴 Fail (missing trigger & `hms_app` role) |
| **Backend Total** | **241** | **231** | **3** | **1 (5 tests)** | **1** | `manage.py check`: **0 issues** |
| **Frontend (`admin-panel`)** | **0** | — | — | — | — | `tsc --noEmit` & `vite build` pass; **0 unit/E2E tests** |

### 12.2 Test Results Chart

```mermaid
xychart-beta
    title "Executed Backend Test Results by Module"
    x-axis ["Core+Clinic", "Hospitals", "Doctors", "Patients", "Pharmacy", "Diagnostic", "Accounting"]
    y-axis "Test Count" 0 --> 120
    bar [112, 13, 30, 22, 10, 44, 1]
```

**Explanation:** 231 out of 241 discovered backend tests pass against PostgreSQL. All failures/errors are isolated to `apps.accounting` (`LedgerSecurityTests` and `RLSSecurityTests`), confirming that the missing RLS/trigger migration is the sole failing backend test area.

---

## 13. Development vs. Production Readiness

| Dimension | Current Development State | Production Requirement |
|---|---|---|
| **Web / App Server** | Django `runserver` + Vite dev server (`:3000`) | Gunicorn/Uvicorn + Nginx serving static SPA & proxying `/api` |
| **Containerization** | `docker-compose.yml` runs PostgreSQL 16 only | Multi-service `Dockerfile`s, healthchecks, non-root users |
| **Secrets & Debug** | `DEBUG = True`, hardcoded `SECRET_KEY` & DB password | Environment variables, `DEBUG = False`, explicit `ALLOWED_HOSTS` |
| **Transport & Cookies** | HTTP local cookies (`Secure = False`) | HTTPS, `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True` |
| **API Hardening** | No global DRF auth/permission defaults; no pagination | Global `SessionAuthentication` + `IsAuthenticated`, pagination, rate limiting |

---

## 14. Recommended Development Roadmap

1. **Phase A — Security & Accounting Foundation (P0):**
   - Restore/create `apps.accounting` migrations for `hms_app` role, PostgreSQL RLS policies, and `transactions` append-only triggers; implement Accounting serializers, ViewSets, URLs, and permissions.
   - Configure `REST_FRAMEWORK` `DEFAULT_AUTHENTICATION_CLASSES` and `DEFAULT_PERMISSION_CLASSES` in `hms/settings.py`; externalize secrets via env vars.
2. **Phase B — Backend Bugfixes & Auth Readiness (P1):**
   - Add `GET /api/auth/csrf/` and expose read-only `is_superuser` on auth profile responses (`LoginView`, `UserProfileView`).
   - Fix `apps/diagnostic/views.py:213` (`-created_at`), wire `apps/diagnostic/signals.py` in `apps.py`, scope `apps/pharmacy/admin.py`, and add missing `__init__.py` files (`apps/`, `clinic/`, `hospitals/`).
3. **Phase C — React Authentication & Live Hospital Integration (P1):**
   - Build `/login`, `AuthContext`, `ProtectedRoute`, and `X-Hospital-ID` switcher in `frontend/admin-panel/`; verify `VITE_USE_MOCK_HOSPITALS=false` end-to-end against Django.
4. **Phase D — Remaining Modules & Production Hardening (P2):**
   - Build React modules for Employees, Doctors, Patients, Clinic, Pharmacy, Diagnostic, and Accounting; add Vitest/Playwright frontend tests, DRF pagination, OpenAPI docs, and production Docker/Nginx deployment.

---

## 15. Final Verdict & Classification

| Classification | Components |
|---|---|
| ✅ **Implemented & Verified** | `apps.core` (39/39), `apps.hospitals` (13/13), `apps.doctors` (30/30), `apps.patients` (22/22), `apps.clinic` (73/73), `apps.pharmacy` (10/10), `apps.diagnostic` (44/45 pass, 1 skip) |
| ⚠️ **Implemented (Needs Live Verification)** | `frontend/admin-panel/` Hospital Management UI & `hospitalService.ts` with `VITE_USE_MOCK_HOSPITALS=false`; `apps/diagnostic/signals.py` |
| ⚠️ **Partially Implemented** | `apps.accounting` (models + `0001_initial.py` only); `frontend/admin-panel/` (2 dashboards + Hospital Management complete; auth & 17 sub-pages pending) |
| ⚠️ **Placeholder** | 17 React `<PlaceholderPage />` routes; `MedicineSale.invoice_id`; `InvoiceItem.blood_issue_id` / `emergency_case_id` |
| ❌ **Missing** | Nurse app, Management Service app, Blood Bank app, Accounting APIs, Frontend Login/Auth/Tests, Production Docker/Nginx setup |
| 🔴 **Security Risk** | Missing Accounting RLS/triggers; no DRF global `DEFAULT_AUTHENTICATION_CLASSES`/`DEFAULT_PERMISSION_CLASSES`; `DEBUG=True` & hardcoded `SECRET_KEY`; unscoped `pharmacy/admin.py`; `IsHospitalStaff` no-header fallback |
