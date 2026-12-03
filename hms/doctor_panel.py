import uuid
from django.contrib.auth import authenticate, login, logout
from django.db.models import Q
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse
from django.utils.html import escape
from apps.clinic.models import Appointment, Consultation, Diagnosis, Prescription
from apps.diagnostic.models import DiagnosticTest, TestOrder, TestOrderItem
from apps.doctors.models import Doctor
from apps.hospitals.models import Hospital


def find_doctor_for_user(user):
    if not user or not user.is_authenticated:
        return None
    query = Q()
    if user.email:
        query |= Q(email__iexact=user.email)
    emp_fields = (
        {f.name for f in Doctor._meta.get_field("employee").related_model._meta.get_fields()}
        if hasattr(Doctor, "employee")
        else set()
    )
    if "user" in emp_fields:
        query |= Q(employee__user=user)
    if "email" in emp_fields and user.email:
        query |= Q(employee__email__iexact=user.email)
    if query:
        return Doctor.objects.filter(query).first()
    return None


def _model_field_names(model):
    return {f.name for f in model._meta.get_fields() if hasattr(f, "attname") or f.is_relation}


def _resolve_hospital_id(appt, doctor=None):
    for obj in (
        appt,
        getattr(appt, "patient_visit", None),
        getattr(appt, "patient", None),
        doctor,
        getattr(doctor, "employee", None) if doctor else None,
    ):
        if not obj:
            continue
        if getattr(obj, "hospital_id", None):
            return obj.hospital_id
        hosp = getattr(obj, "hospital", None)
        if hosp and getattr(hosp, "id", None):
            return hosp.id
    first_hosp = Hospital.objects.first()
    return first_hosp.id if first_hosp else None


def _find_panel_url(keywords, fallback):
    try:
        from django.urls import get_resolver

        resolver = get_resolver()
        candidates = []

        def walk(patterns, prefix=""):
            for p in patterns:
                route = prefix + str(p.pattern)
                clean = route.replace("^", "").replace("$", "")
                if "<" not in clean and "(" not in clean:
                    if not clean.startswith("/"):
                        clean = "/" + clean
                    candidates.append(clean)
                if hasattr(p, "url_patterns"):
                    walk(p.url_patterns, route)

        walk(resolver.url_patterns)
        for kw in keywords:
            for path in candidates:
                low = path.lower()
                if kw in low and "admin" not in low:
                    return path
    except Exception:
        pass
    return fallback


def _get_diagnostic_panel_url():
    for name in ("diagnostic:panel", "diagnostic:dashboard", "diagnostic:orders", "diagnostic:home"):
        try:
            return reverse(name)
        except NoReverseMatch:
            continue
    return _find_panel_url(["diagnostic-panel", "diagnostic_panel", "diagnostic"], "/api/diagnostic/")


def _get_accounts_panel_url():
    for name in ("accounts:panel", "accounts:dashboard", "accounts:billing", "accounts:home"):
        try:
            return reverse(name)
        except NoReverseMatch:
            continue
    return _find_panel_url(["accounts-panel", "accounts_panel", "billing", "accounts"], "/api/accounts/")


def _create_diagnostic_order(appt, doctor, selected_tests, clinical_note=""):
    if not selected_tests:
        return None

    hosp_id = _resolve_hospital_id(appt, doctor)
    order_fields = _model_field_names(TestOrder)
    order_kwargs = {}

    if ("hospital_id" in order_fields or "hospital" in order_fields) and hosp_id:
        order_kwargs["hospital_id"] = hosp_id

    if "patient" in order_fields and getattr(appt, "patient", None):
        order_kwargs["patient"] = appt.patient
    if "patient_visit" in order_fields and getattr(appt, "patient_visit", None):
        order_kwargs["patient_visit"] = appt.patient_visit
    if "appointment" in order_fields:
        order_kwargs["appointment"] = appt
    if "doctor" in order_fields:
        order_kwargs["doctor"] = doctor
    if "ordered_by" in order_fields:
        order_kwargs["ordered_by"] = doctor

    for code_field in ("order_number", "order_code", "reference_number", "code"):
        if code_field in order_fields:
            order_kwargs[code_field] = f"LAB-{uuid.uuid4().hex[:8].upper()}"
            break

    for status_field in ("status", "order_status"):
        if status_field in order_fields:
            field_obj = TestOrder._meta.get_field(status_field)
            if getattr(field_obj, "choices", None):
                choice_vals = [c[0] for c in field_obj.choices]
                for preferred in ("ordered", "pending", "requested", "open", "created"):
                    if preferred in choice_vals:
                        order_kwargs[status_field] = preferred
                        break
                else:
                    order_kwargs[status_field] = choice_vals[0]
            else:
                order_kwargs[status_field] = "ordered"
            break

    for note_field in ("notes", "clinical_notes", "remarks", "reason"):
        if note_field in order_fields and clinical_note:
            order_kwargs[note_field] = clinical_note
            break

    order = TestOrder.objects.create(**order_kwargs)

    item_fields = _model_field_names(TestOrderItem)
    for test in selected_tests:
        item_kwargs = {}
        if "order" in item_fields:
            item_kwargs["order"] = order
        elif "test_order" in item_fields:
            item_kwargs["test_order"] = order

        if "test" in item_fields:
            item_kwargs["test"] = test
        elif "diagnostic_test" in item_fields:
            item_kwargs["diagnostic_test"] = test

        if ("hospital_id" in item_fields or "hospital" in item_fields) and hosp_id:
            item_kwargs["hospital_id"] = hosp_id

        if "price" in item_fields and hasattr(test, "price") and test.price is not None:
            item_kwargs["price"] = test.price
        elif "unit_price" in item_fields and hasattr(test, "price") and test.price is not None:
            item_kwargs["unit_price"] = test.price

        if "status" in item_fields:
            item_field_obj = TestOrderItem._meta.get_field("status")
            if getattr(item_field_obj, "choices", None):
                choice_vals = [c[0] for c in item_field_obj.choices]
                for preferred in ("pending", "ordered", "requested", "open"):
                    if preferred in choice_vals:
                        item_kwargs["status"] = preferred
                        break
                else:
                    item_kwargs["status"] = choice_vals[0]
            else:
                item_kwargs["status"] = "pending"

        TestOrderItem.objects.create(**item_kwargs)

    return order


def _get_orders_for_appointment(appt):
    order_fields = _model_field_names(TestOrder)
    q = Q()
    if "appointment" in order_fields:
        q |= Q(appointment=appt)
    if "patient_visit" in order_fields and getattr(appt, "patient_visit", None):
        q |= Q(patient_visit=appt.patient_visit)
    if not q:
        return []
    return list(TestOrder.objects.filter(q).order_by("-id")[:10])


def _apply_followup_details(cons, followup_needed, followup_date, followup_note):
    cons_fields = _model_field_names(Consultation)
    updated_cons = []

    if "follow_up_required" in cons_fields:
        cons.follow_up_required = followup_needed
        updated_cons.append("follow_up_required")
    elif "followup_required" in cons_fields:
        cons.followup_required = followup_needed
        updated_cons.append("followup_required")

    for date_field in ("follow_up_date", "followup_date", "next_visit_date"):
        if date_field in cons_fields:
            setattr(cons, date_field, followup_date or None)
            updated_cons.append(date_field)
            break

    for note_field in ("follow_up_notes", "followup_notes", "follow_up_note"):
        if note_field in cons_fields:
            setattr(cons, note_field, followup_note if followup_needed else "")
            updated_cons.append(note_field)
            break

    if updated_cons:
        cons.save(update_fields=updated_cons)
        return

    base_advice = (cons.advice or "").splitlines()
    clean_lines = [ln for ln in base_advice if not ln.startswith("[Follow-Up]")]
    if followup_needed:
        details = []
        if followup_date:
            details.append(f"Date: {followup_date}")
        if followup_note:
            details.append(followup_note)
        tag = f"[Follow-Up] Needed ({' | '.join(details) if details else 'Scheduled'})"
        clean_lines.append(tag)
    cons.advice = "\n".join(clean_lines).strip()
    cons.save(update_fields=["advice"])


def _extract_followup_state(cons):
    cons_fields = _model_field_names(Consultation) if cons else set()
    needed = False
    f_date = ""
    f_note = ""

    if cons:
        if "follow_up_required" in cons_fields:
            needed = bool(cons.follow_up_required)
        elif "followup_required" in cons_fields:
            needed = bool(cons.followup_required)

        for date_field in ("follow_up_date", "followup_date", "next_visit_date"):
            if date_field in cons_fields and getattr(cons, date_field, None):
                f_date = str(getattr(cons, date_field))
                break

        for note_field in ("follow_up_notes", "followup_notes", "follow_up_note"):
            if note_field in cons_fields and getattr(cons, note_field, None):
                f_note = str(getattr(cons, note_field))
                break

        if not needed and cons.advice:
            for ln in cons.advice.splitlines():
                if ln.startswith("[Follow-Up]"):
                    needed = True
                    rest = ln.replace("[Follow-Up]", "", 1).strip()
                    if rest.startswith("Needed"):
                        rest = rest[len("Needed"):].strip()
                    if rest.startswith("(") and rest.endswith(")"):
                        rest = rest[1:-1].strip()
                    if "Date:" in rest:
                        parts = [p.strip() for p in rest.split("|")]
                        for p in parts:
                            if p.startswith("Date:"):
                                f_date = p.replace("Date:", "", 1).strip()
                            else:
                                f_note = (f_note + " " + p).strip()
                    else:
                        f_note = rest
                    break

    return needed, f_date, f_note


def doctor_panel_view(request):
    csrf_token = get_token(request)
    msg = ""

    # 1. Logout
    if request.method == "POST" and request.POST.get("action") == "logout":
        logout(request)
        return redirect("/doctor-panel/")

    # 2. Doctor Login
    if request.method == "POST" and request.POST.get("action") == "login":
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=email, password=password)
        if not user:
            user = authenticate(request, email=email, password=password)
        if user and user.is_active:
            login(request, user)
            return redirect("/doctor-panel/")
        msg = "Invalid email or password!"

    if not request.user.is_authenticated:
        return HttpResponse(f"""
        <html><head><title>Doctor Login</title>
        <style>
            body {{ font-family: Arial, sans-serif; background: #f4f6f9; display: flex; justify-content: center; align-items: center; height: 100vh; }}
            .card {{ background: white; padding: 30px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); width: 340px; }}
            input {{ width: 100%; padding: 10px; margin: 8px 0 15px; border: 1px solid #ccc; border-radius: 4px; box-sizing: border-box; }}
            button {{ width: 100%; padding: 10px; background: #0d6efd; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold; }}
            .err {{ color: #dc3545; margin-bottom: 10px; }}
        </style></head><body>
        <div class="card">
            <h2>Doctor Portal Login</h2>
            <div class="err">{escape(msg)}</div>
            <form method="post">
                <input type="hidden" name="csrfmiddlewaretoken" value="{csrf_token}">
                <input type="hidden" name="action" value="login">
                <label>Doctor Email</label>
                <input type="email" name="email" value="doctor@hms.com" required>
                <label>Password</label>
                <input type="password" name="password" value="12345678" required>
                <button type="submit">Login as Doctor</button>
            </form>
        </div></body></html>
        """)

    doctor = find_doctor_for_user(request.user)

    if not doctor:
        all_docs = ", ".join(f"{d} ({d.email or 'no-email'})" for d in Doctor.objects.all()[:10])
        return HttpResponse(f"""
        <html><body style="font-family:Arial;padding:40px;">
            <h3>Logged in as {escape(request.user.email)}, but no matching Doctor record found by email.</h3>
            <p>Available doctors: {escape(all_docs or 'None')}</p>
            <form method="post">
                <input type="hidden" name="csrfmiddlewaretoken" value="{csrf_token}">
                <input type="hidden" name="action" value="logout">
                <button type="submit">Logout</button>
            </form>
        </body></html>
        """)

    # 3. Save Consultation / Diagnosis / Prescription / Diagnostic Order / Follow-up / Complete
    if request.method == "POST" and request.POST.get("action") == "save_consult":
        appt_id = request.POST.get("appt_id")
        appt = Appointment.objects.filter(id=appt_id, doctor=doctor).first()
        if appt and appt.patient_visit:
            hosp_id = _resolve_hospital_id(appt, doctor)
            cons_defaults = {}
            cons_fields = _model_field_names(Consultation)
            if "hospital_id" in cons_fields and hosp_id:
                cons_defaults["hospital_id"] = hosp_id

            cons, _ = Consultation.objects.get_or_create(
                patient_visit=appt.patient_visit,
                doctor=doctor,
                appointment=appt,
                defaults=cons_defaults,
            )
            if "hospital_id" in cons_fields and hosp_id and not getattr(cons, "hospital_id", None):
                cons.hospital_id = hosp_id

            cons.complaints = request.POST.get("complaints", "")
            cons.examination_notes = request.POST.get("examination_notes", "")
            cons.advice = request.POST.get("advice", "")
            cons.save()

            followup_needed = request.POST.get("followup_needed") == "1"
            followup_date = request.POST.get("followup_date", "").strip()
            followup_note = request.POST.get("followup_note", "").strip()
            _apply_followup_details(cons, followup_needed, followup_date, followup_note)

            diag_name = request.POST.get("diagnosis_name", "").strip()
            if diag_name:
                diag_fields = _model_field_names(Diagnosis)
                diag_defaults = {
                    "diagnosis_name": diag_name,
                    "icd_code": request.POST.get("icd_code", ""),
                    "notes": request.POST.get("diag_notes", ""),
                }
                if "hospital_id" in diag_fields and hosp_id:
                    diag_defaults["hospital_id"] = hosp_id
                Diagnosis.objects.update_or_create(
                    consultation=cons,
                    defaults=diag_defaults,
                )

            pres_notes = request.POST.get("pres_notes", "").strip()
            if pres_notes:
                pres_fields = _model_field_names(Prescription)
                pres_defaults = {"notes": pres_notes}
                if "hospital_id" in pres_fields and hosp_id:
                    pres_defaults["hospital_id"] = hosp_id
                Prescription.objects.update_or_create(
                    consultation=cons,
                    defaults=pres_defaults,
                )

            selected_test_ids = request.POST.getlist("diagnostic_tests")
            created_order = None
            if selected_test_ids:
                selected_tests = list(DiagnosticTest.objects.filter(id__in=selected_test_ids))
                created_order = _create_diagnostic_order(
                    appt=appt,
                    doctor=doctor,
                    selected_tests=selected_tests,
                    clinical_note=diag_name or cons.complaints,
                )

            if request.POST.get("mark_complete") == "1":
                appt.status = "completed"
                appt.save(update_fields=["status"])

            patient_id_val = getattr(appt.patient, "id", "") or getattr(appt.patient, "patient_code", "")
            if created_order:
                diag_url = _get_diagnostic_panel_url()
                sep = "&" if "?" in diag_url else "?"
                return redirect(f"{diag_url}{sep}patient_id={patient_id_val}&order_id={created_order.id}")

            accounts_url = _get_accounts_panel_url()
            sep = "&" if "?" in accounts_url else "?"
            return redirect(f"{accounts_url}{sep}patient_id={patient_id_val}&visit_id={appt.patient_visit.id}")

    appointments = (
        Appointment.objects.filter(doctor=doctor)
        .select_related("patient", "patient_visit")
        .order_by("-appointment_date", "-appointment_time")
    )
    selected_id = request.GET.get("appt") or (str(appointments[0].id) if appointments else "")
    selected_appt = next((a for a in appointments if str(a.id) == selected_id), None)

    cons = None
    diag = None
    pres = None
    existing_orders = []
    if selected_appt:
        cons = Consultation.objects.filter(appointment=selected_appt).first()
        if cons:
            diag = Diagnosis.objects.filter(consultation=cons).first()
            pres = Prescription.objects.filter(consultation=cons).first()
        existing_orders = _get_orders_for_appointment(selected_appt)

    followup_needed, followup_date, followup_note = _extract_followup_state(cons)

    test_qs = DiagnosticTest.objects.all()
    hosp_id = _resolve_hospital_id(selected_appt, doctor) if selected_appt else _resolve_hospital_id(None, doctor)
    if hosp_id and "hospital_id" in _model_field_names(DiagnosticTest):
        hosp_tests = test_qs.filter(hospital_id=hosp_id)
        if hosp_tests.exists():
            test_qs = hosp_tests
    available_tests = list(test_qs.order_by("id")[:50])

    rows_html = ""
    for a in appointments:
        active = "background:#e7f1ff;font-weight:bold;" if selected_appt and a.id == selected_appt.id else ""
        badge_color = (
            "#198754"
            if a.status == "checked_in"
            else ("#6c757d" if a.status == "completed" else "#0d6efd")
        )
        rows_html += f"""
        <tr style="{active}">
            <td>{escape(str(a.patient))}</td>
            <td>{escape(str(a.appointment_date))} {escape(str(a.appointment_time))}</td>
            <td><span style="background:{badge_color};color:#fff;padding:3px 8px;border-radius:12px;font-size:12px;">{escape(a.status)}</span></td>
            <td><a href="/doctor-panel/?appt={a.id}" style="color:#0d6efd;text-decoration:none;">Open Workspace &rarr;</a></td>
        </tr>
        """

    workspace_html = "<p>No appointment selected.</p>"
    if selected_appt:
        visit_info = (
            f"Visit ID: {selected_appt.patient_visit.id}"
            if selected_appt.patient_visit
            else "Not checked in yet (No PatientVisit)"
        )
        disabled_attr = "" if selected_appt.patient_visit else "disabled"
        warn_html = (
            ""
            if selected_appt.patient_visit
            else "<p style='color:#dc3545;'><b>Note:</b> Receptionist must check-in this patient before saving consultation.</p>"
        )

        if available_tests:
            test_checkboxes = ""
            for t in available_tests:
                price_txt = f" (৳{escape(str(t.price))})" if hasattr(t, "price") and t.price is not None else ""
                test_checkboxes += (
                    f"<label style='display:inline-block;margin-right:14px;margin-bottom:6px;'>"
                    f"<input type='checkbox' name='diagnostic_tests' value='{t.id}' {disabled_attr}> "
                    f"{escape(str(t))}{price_txt}</label>"
                )
            diag_box_html = f"""
            <div style="background:#f8fafc;border:1px solid #cbd5e1;padding:12px;border-radius:6px;margin:10px 0 14px;">
                <b>Diagnostic Tests Needed (Auto-creates order &amp; opens Diagnostic):</b><br>
                <div style="margin-top:8px;">{test_checkboxes}</div>
            </div>
            """
        else:
            diag_box_html = """
            <div style="background:#fff3cd;border:1px solid #ffecb5;padding:10px;border-radius:6px;margin:10px 0 14px;font-size:13px;">
                No <b>DiagnosticTest</b> items found yet. Add tests in Admin &rarr; Diagnostic &rarr; Diagnostic tests to select and send them to Diagnostic.
            </div>
            """

        followup_box_html = f"""
        <div style="background:#f8fafc;border:1px solid #cbd5e1;padding:12px;border-radius:6px;margin:10px 0 12px;">
            <label style="display:flex;align-items:center;gap:8px;font-weight:bold;margin:0;">
                <input type="checkbox" name="followup_needed" value="1" {"checked" if followup_needed else ""} {disabled_attr}>
                Follow-Up Needed (Optional)
            </label>
            <div style="display:grid;grid-template-columns:1fr 2fr;gap:10px;margin-top:10px;">
                <div>
                    <label style="font-size:12px;color:#475569;">Follow-Up Date (Optional)</label>
                    <input type="date" name="followup_date" value="{escape(followup_date)}" {disabled_attr} style="width:100%;padding:7px;border:1px solid #ccc;border-radius:4px;box-sizing:border-box;">
                </div>
                <div>
                    <label style="font-size:12px;color:#475569;">Follow-Up Note (Optional)</label>
                    <input type="text" name="followup_note" value="{escape(followup_note)}" placeholder="e.g. Come back with test report" {disabled_attr} style="width:100%;padding:7px;border:1px solid #ccc;border-radius:4px;box-sizing:border-box;margin:0;">
                </div>
            </div>
        </div>
        """

        if existing_orders:
            orders_li = "".join(f"<li>{escape(str(o))}</li>" for o in existing_orders)
            orders_history_html = f"""
            <div style="margin-top:16px;padding-top:12px;border-top:1px solid #e2e8f0;">
                <b>Sent Diagnostic Orders for this Patient:</b>
                <ul style="margin:6px 0 0 18px;font-size:13px;">{orders_li}</ul>
            </div>
            """
        else:
            orders_history_html = ""

        workspace_html = f"""
        <h3>Workspace: {escape(str(selected_appt.patient))}</h3>
        <p><b>Reason:</b> {escape(selected_appt.reason or 'N/A')} | <b>Status:</b> {escape(selected_appt.status)} | <b>{escape(visit_info)}</b></p>
        {warn_html}
        <form method="post">
            <input type="hidden" name="csrfmiddlewaretoken" value="{csrf_token}">
            <input type="hidden" name="action" value="save_consult">
            <input type="hidden" name="appt_id" value="{selected_appt.id}">

            <label>Chief Complaints</label>
            <textarea name="complaints" rows="2" {disabled_attr}>{escape(cons.complaints if cons else '')}</textarea>

            <label>Examination Notes</label>
            <textarea name="examination_notes" rows="2" {disabled_attr}>{escape(cons.examination_notes if cons else '')}</textarea>

            <label>Diagnosis Name</label>
            <input type="text" name="diagnosis_name" value="{escape(diag.diagnosis_name if diag else '')}" {disabled_attr}>

            <label>ICD Code</label>
            <input type="text" name="icd_code" value="{escape(diag.icd_code if diag else '')}" {disabled_attr}>

            <label>Prescription (Medicines & Dosage)</label>
            <textarea name="pres_notes" rows="3" {disabled_attr}>{escape(pres.notes if pres else '')}</textarea>

            <label>Doctor Advice</label>
            <textarea name="advice" rows="2" {disabled_attr}>{escape(cons.advice if cons else '')}</textarea>

            {diag_box_html}

            {followup_box_html}

            <div style="margin:12px 0;">
                <label><input type="checkbox" name="mark_complete" value="1" {"checked" if selected_appt.status == "completed" else ""} {disabled_attr}> Mark Appointment as Completed</label>
            </div>
            <button type="submit" {disabled_attr}>Save Clinical Record</button>
        </form>
        {orders_history_html}
        """

    return HttpResponse(f"""
    <html><head><title>Doctor Panel - {escape(str(doctor))}</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 0; background: #f4f6f9; }}
        .topbar {{ background: #1e293b; color: white; padding: 14px 24px; display: flex; justify-content: space-between; align-items: center; }}
        .container {{ display: grid; grid-template-columns: 1.1fr 1fr; gap: 20px; padding: 20px; }}
        .box {{ background: white; padding: 20px; border-radius: 8px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
        table {{ width: 100%; border-collapse: collapse; }}
        th, td {{ padding: 10px; border-bottom: 1px solid #eee; text-align: left; font-size: 14px; }}
        input[type=text], textarea {{ width: 100%; padding: 8px; margin: 5px 0 12px; border: 1px solid #ccc; border-radius: 4px; box-sizing: border-box; }}
        button {{ padding: 10px 16px; background: #198754; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold; }}
        .logout {{ background: #dc3545; padding: 6px 12px; }}
        .toast {{ background: #d1e7dd; color: #0f5132; padding: 10px 20px; margin: 15px 20px 0; border-radius: 6px; }}
    </style></head><body>
    <div class="topbar">
        <div><b>HMS Doctor Panel</b> &mdash; {escape(str(doctor))} ({escape(request.user.email)})</div>
        <form method="post" style="margin:0;">
            <input type="hidden" name="csrfmiddlewaretoken" value="{csrf_token}">
            <input type="hidden" name="action" value="logout">
            <button type="submit" class="logout">Logout</button>
        </form>
    </div>
    {f'<div class="toast">{escape(msg)}</div>' if msg else ''}
    <div class="container">
        <div class="box">
            <h3>My Appointments Queue</h3>
            <table>
                <thead><tr><th>Patient</th><th>Date & Time</th><th>Status</th><th>Action</th></tr></thead>
                <tbody>{rows_html or '<tr><td colspan="4">No appointments assigned.</td></tr>'}</tbody>
            </table>
        </div>
        <div class="box">{workspace_html}</div>
    </div>
    </body></html>
    """)