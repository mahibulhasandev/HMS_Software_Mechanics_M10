from apps.core.models import DepartmentType
from apps.workflow.models import WorkflowInstance, WorkflowTask
from apps.workflow.services import WorkflowOrchestrator


def on_visit_checked_in(appointment, visit):
    """
    Called inside AppointmentViewSet.check_in atomic transaction after first-time
    PatientVisit creation. Creates WorkflowInstance + assigned Consultation task.
    """
    wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)
    assigned_employee = getattr(appointment.doctor, "employee", None)

    def _handler(event, workflow):
        WorkflowOrchestrator.create_task(
            workflow=workflow,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"consultation:{visit.id}",
            title=f"Consultation - {visit.patient.full_name}",
            is_required=True,
            assigned_employee=assigned_employee,
            initial_status=WorkflowTask.Status.READY,
            metadata={"appointment_id": str(appointment.id)},
        )

    return WorkflowOrchestrator.handle_event(
        hospital_id=visit.hospital_id,
        event_type="visit.checked_in",
        idempotency_key=f"visit.checked_in:{visit.id}",
        source_department=DepartmentType.CLINICAL,
        source_object_id=visit.id,
        workflow_id=wf.id,
        payload={"appointment_id": str(appointment.id), "visit_id": str(visit.id)},
        handler=_handler,
    )


def on_walk_in_visit_created(visit):
    """
    Called inside PatientVisitViewSet.perform_create atomic transaction for walk-in visits.
    Creates WorkflowInstance + unassigned Consultation task.
    """
    wf = WorkflowOrchestrator.ensure_workflow_for_visit(visit)

    def _handler(event, workflow):
        WorkflowOrchestrator.create_task(
            workflow=workflow,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CONSULTATION,
            idempotency_key=f"consultation:{visit.id}",
            title=f"Walk-in Consultation - {visit.patient.full_name}",
            is_required=True,
            assigned_employee=None,
            initial_status=WorkflowTask.Status.READY,
            metadata={"walk_in": True},
        )

    return WorkflowOrchestrator.handle_event(
        hospital_id=visit.hospital_id,
        event_type="visit.walk_in_created",
        idempotency_key=f"visit.walk_in_created:{visit.id}",
        source_department=DepartmentType.ADMINISTRATIVE,
        source_object_id=visit.id,
        workflow_id=wf.id,
        payload={"visit_id": str(visit.id)},
        handler=_handler,
    )


def on_visit_cancelled(visit, *, actor_user=None, actor_employee=None, reason: str):
    """
    Delegates PatientVisit cancellation to WorkflowOrchestrator.cancel_visit()
    so WorkflowInstance, open WorkflowTasks, and linked Appointments stay consistent.
    """
    return WorkflowOrchestrator.cancel_visit(
        visit.id,
        actor_user=actor_user,
        actor_employee=actor_employee,
        reason=reason,
    )


def _get_or_create_consultation_task(workflow, consultation, doctor_employee):
    """
    Reuses the visit's initial `consultation:{visit_id}` task if it is unassigned to
    another Consultation (or already linked to this Consultation); otherwise creates
    a per-consultation task `consultation:{consultation.id}` so multiple consultations
    on the same visit are tracked independently.
    """
    visit_task = WorkflowTask.objects.filter(
        workflow=workflow,
        idempotency_key=f"consultation:{consultation.patient_visit_id}",
    ).first()
    if visit_task and (not visit_task.reference_id or str(visit_task.reference_id) == str(consultation.id)):
        if not visit_task.reference_id:
            visit_task.reference_model = "clinic.Consultation"
            visit_task.reference_id = consultation.id
            visit_task.save(update_fields=["reference_model", "reference_id", "updated_at"])
        return visit_task

    task, _ = WorkflowOrchestrator.create_task(
        workflow=workflow,
        department_type=DepartmentType.CLINICAL,
        task_type=WorkflowTask.TaskType.CONSULTATION,
        idempotency_key=f"consultation:{consultation.id}" if visit_task else f"consultation:{consultation.patient_visit_id}",
        title=f"Consultation - {consultation.patient_visit.patient.full_name}",
        is_required=True,
        assigned_employee=doctor_employee,
        reference_model="clinic.Consultation",
        reference_id=consultation.id,
        initial_status=WorkflowTask.Status.READY,
    )
    return task


def on_consultation_started(consultation, *, actor_user=None, actor_employee=None):
    """
    Called inside ConsultationViewSet.perform_create after Consultation creation.
    Links the Consultation reference and moves the Clinic task to IN_PROGRESS.
    """
    wf = WorkflowOrchestrator.ensure_workflow_for_visit(consultation.patient_visit)
    doctor_employee = getattr(consultation.doctor, "employee", None)

    def _handler(event, workflow):
        task = _get_or_create_consultation_task(workflow, consultation, doctor_employee)
        if task.status in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
            WorkflowOrchestrator.start_task(
                task.id,
                actor_user=actor_user,
                actor_employee=actor_employee,
                assigned_employee=doctor_employee,
            )

    return WorkflowOrchestrator.handle_event(
        hospital_id=consultation.hospital_id,
        event_type="consultation.started",
        idempotency_key=f"consultation.started:{consultation.id}",
        source_department=DepartmentType.CLINICAL,
        source_object_id=consultation.id,
        workflow_id=wf.id,
        payload={"consultation_id": str(consultation.id)},
        handler=_handler,
    )


def on_consultation_completed(consultation, *, actor_user=None, actor_employee=None):
    """
    Called inside ConsultationViewSet.complete.
    Completes the Consultation task, creates downstream Pharmacy/Diagnostic tasks
    only for existing Prescriptions and non-cancelled TestOrders, tracks any open
    sibling consultations, and evaluates final PatientVisit completion via WorkflowOrchestrator.
    """
    from apps.clinic.models import Consultation, Prescription
    from apps.diagnostic.models import TestOrder

    wf = WorkflowOrchestrator.ensure_workflow_for_visit(consultation.patient_visit)
    doctor_employee = getattr(consultation.doctor, "employee", None)

    def _handler(event, workflow):
        task = _get_or_create_consultation_task(workflow, consultation, doctor_employee)

        if task.status in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
            WorkflowOrchestrator.start_task(
                task.id,
                actor_user=actor_user,
                actor_employee=actor_employee,
                assigned_employee=doctor_employee,
            )

        # Ensure any open sibling consultations on the same visit have active tasks
        # before calling try_complete_visit().
        sibling_open_consults = (
            Consultation.objects.select_related("doctor__employee")
            .filter(
                patient_visit_id=workflow.patient_visit_id,
                status=Consultation.Status.IN_PROGRESS,
            )
            .exclude(pk=consultation.pk)
        )
        for sib in sibling_open_consults:
            sib_doc_emp = getattr(sib.doctor, "employee", None)
            sib_task = _get_or_create_consultation_task(workflow, sib, sib_doc_emp)
            if sib_task.status in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
                WorkflowOrchestrator.start_task(sib_task.id, assigned_employee=sib_doc_emp)

        # A prescription is only a Pharmacy work item when it contains at least
        # one medicine item. Doctor Portal may create an empty Prescription as
        # the source reference for a diagnostic-only order; keep that record but
        # do not create a required, undispensable Pharmacy task for it.
        prescriptions = Prescription.objects.select_related("consultation").filter(
            consultation__patient_visit_id=workflow.patient_visit_id,
            items__isnull=False,
        ).distinct()
        for rx in prescriptions:
            if rx.consultation.patient_visit_id == workflow.patient_visit_id:
                WorkflowOrchestrator.create_task(
                    workflow=workflow,
                    department_type=DepartmentType.PHARMACY,
                    task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE,
                    idempotency_key=f"pharmacy_dispense:{rx.id}",
                    title=f"Dispense Prescription - {workflow.patient.full_name}",
                    is_required=True,
                    reference_model="clinic.Prescription",
                    reference_id=rx.id,
                    initial_status=WorkflowTask.Status.READY,
                )

        orders = TestOrder.objects.filter(patient_visit_id=workflow.patient_visit_id).exclude(
            status=TestOrder.Status.CANCELLED
        )
        for order in orders:
            WorkflowOrchestrator.create_task(
                workflow=workflow,
                department_type=DepartmentType.DIAGNOSTIC,
                task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
                idempotency_key=f"diagnostic_order:{order.id}",
                title=f"Diagnostic Order - {workflow.patient.full_name}",
                is_required=True,
                reference_model="diagnostic.TestOrder",
                reference_id=order.id,
                initial_status=WorkflowTask.Status.READY,
            )

        if task.status != WorkflowTask.Status.COMPLETED:
            WorkflowOrchestrator.complete_task(
                task.id,
                actor_user=actor_user,
                actor_employee=actor_employee,
                reason="Consultation completed by doctor.",
                check_completion=False,
            )

        WorkflowOrchestrator.create_task(
            workflow=workflow,
            department_type=DepartmentType.ACCOUNTING,
            task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            idempotency_key=f"billing_settlement:{workflow.patient_visit_id}",
            title=f"Billing Settlement - {workflow.patient.full_name}",
            is_required=True,
            reference_model="",
            reference_id=None,
            initial_status=WorkflowTask.Status.READY,
        )

        WorkflowOrchestrator.create_task(
            workflow=workflow,
            department_type=DepartmentType.CLINICAL,
            task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT,
            idempotency_key=f"clinic_checkout:{workflow.patient_visit_id}",
            title=f"Clinic Checkout - {workflow.patient.full_name}",
            is_required=True,
            reference_model="",
            reference_id=None,
            initial_status=WorkflowTask.Status.READY,
        )

        WorkflowOrchestrator.try_complete_visit(workflow.id)

    return WorkflowOrchestrator.handle_event(
        hospital_id=consultation.hospital_id,
        event_type="consultation.completed",
        idempotency_key=f"consultation.completed:{consultation.id}",
        source_department=DepartmentType.CLINICAL,
        source_object_id=consultation.id,
        workflow_id=wf.id,
        payload={"consultation_id": str(consultation.id)},
        handler=_handler,
    )


def on_pharmacy_dispensed(sale, prescription, summary_status: str):
    """
    Called inside dispense_prescription after MedicineSale & StockTransaction creation.
    """
    from apps.pharmacy.models import MedicineSale

    consultation = getattr(prescription, "consultation", None)
    visit = getattr(consultation, "patient_visit", None) if consultation else None
    if not visit:
        return None

    wf = WorkflowInstance.objects.filter(patient_visit_id=visit.id).first()
    if not wf:
        return None

    def _handler(event, workflow):
        task, _ = WorkflowOrchestrator.create_task(
            workflow=workflow,
            department_type=DepartmentType.PHARMACY,
            task_type=WorkflowTask.TaskType.PHARMACY_DISPENSE,
            idempotency_key=f"pharmacy_dispense:{prescription.id}",
            title=f"Dispense Prescription - {workflow.patient.full_name}",
            is_required=True,
            reference_model="clinic.Prescription",
            reference_id=prescription.id,
            initial_status=WorkflowTask.Status.READY,
        )

        if sale.status == MedicineSale.Status.COMPLETED and summary_status == "fully_dispensed":
            if task.status in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
                WorkflowOrchestrator.start_task(task.id)
            if task.status != WorkflowTask.Status.COMPLETED:
                WorkflowOrchestrator.complete_task(
                    task.id,
                    reason="Prescription fully dispensed.",
                )
        elif summary_status in ("partially_dispensed", "fully_dispensed") or sale.status == MedicineSale.Status.DRAFT:
            if task.status in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
                WorkflowOrchestrator.start_task(task.id)

    return WorkflowOrchestrator.handle_event(
        hospital_id=prescription.hospital_id,
        event_type="pharmacy.dispensed",
        idempotency_key=f"pharmacy.dispensed:{sale.id}:{summary_status}",
        source_department=DepartmentType.PHARMACY,
        source_object_id=sale.id,
        workflow_id=wf.id,
        payload={
            "prescription_id": str(prescription.id),
            "sale_id": str(sale.id),
            "summary_status": summary_status,
        },
        handler=_handler,
    )


def on_diagnostic_order_created(test_order):
    """
    Called inside TestOrderViewSet.perform_create when a TestOrder is linked to a PatientVisit.
    """
    if not test_order.patient_visit_id:
        return None

    wf = WorkflowOrchestrator.ensure_workflow_for_visit(test_order.patient_visit)

    def _handler(event, workflow):
        WorkflowOrchestrator.create_task(
            workflow=workflow,
            department_type=DepartmentType.DIAGNOSTIC,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            idempotency_key=f"diagnostic_order:{test_order.id}",
            title=f"Diagnostic Order - {workflow.patient.full_name}",
            is_required=True,
            reference_model="diagnostic.TestOrder",
            reference_id=test_order.id,
            initial_status=WorkflowTask.Status.READY,
        )

    return WorkflowOrchestrator.handle_event(
        hospital_id=test_order.hospital_id,
        event_type="diagnostic.order_created",
        idempotency_key=f"diagnostic.order_created:{test_order.id}",
        source_department=DepartmentType.DIAGNOSTIC,
        source_object_id=test_order.id,
        workflow_id=wf.id,
        payload={"test_order_id": str(test_order.id)},
        handler=_handler,
    )


def on_diagnostic_order_status_changed(
    test_order,
    *,
    reason=None,
    actor_user=None,
    actor_employee=None,
):
    """
    Called inside sync_test_order_status (or cancel_test_order / TestOrderViewSet.perform_update)
    when TestOrder.status transitions.
    """
    from apps.diagnostic.models import TestOrder

    if not test_order.patient_visit_id:
        return None

    wf = WorkflowInstance.objects.filter(patient_visit_id=test_order.patient_visit_id).first()
    if not wf:
        return None

    def _handler(event, workflow):
        task, _ = WorkflowOrchestrator.create_task(
            workflow=workflow,
            department_type=DepartmentType.DIAGNOSTIC,
            task_type=WorkflowTask.TaskType.DIAGNOSTIC_ORDER,
            idempotency_key=f"diagnostic_order:{test_order.id}",
            title=f"Diagnostic Order - {workflow.patient.full_name}",
            is_required=True,
            reference_model="diagnostic.TestOrder",
            reference_id=test_order.id,
            initial_status=WorkflowTask.Status.READY,
        )

        if test_order.status in (TestOrder.Status.SAMPLE_COLLECTED, TestOrder.Status.PROCESSING):
            if task.status in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
                WorkflowOrchestrator.start_task(task.id)
        elif test_order.status == TestOrder.Status.COMPLETED:
            if task.status in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
                WorkflowOrchestrator.start_task(task.id)
            if task.status != WorkflowTask.Status.COMPLETED:
                WorkflowOrchestrator.complete_task(
                    task.id,
                    reason="All diagnostic test items completed.",
                )
        elif test_order.status == TestOrder.Status.CANCELLED:
            if task.status != WorkflowTask.Status.CANCELLED:
                # Downstream diagnostic order cancelled in its own department:
                # mark optional so cancelled diagnostic order does not deadlock visit checkout.
                if task.is_required:
                    task.is_required = False
                    task.save(update_fields=["is_required", "updated_at"])
                cancel_reason = (reason or "").strip() or "Diagnostic test order cancelled."
                WorkflowOrchestrator.cancel_task(
                    task.id,
                    actor_user=actor_user,
                    actor_employee=actor_employee,
                    reason=cancel_reason,
                )

    return WorkflowOrchestrator.handle_event(
        hospital_id=test_order.hospital_id,
        event_type=f"diagnostic.order_{test_order.status}",
        idempotency_key=f"diagnostic.order_status:{test_order.id}:{test_order.status}",
        source_department=DepartmentType.DIAGNOSTIC,
        source_object_id=test_order.id,
        workflow_id=wf.id,
        payload={
            "test_order_id": str(test_order.id),
            "status": test_order.status,
            **({"reason": reason.strip()} if isinstance(reason, str) and reason.strip() else {}),
        },
        handler=_handler,
    )


def on_invoice_payment_recorded(
    *,
    hospital_id,
    patient_visit_id,
    invoice_id,
    payment_id,
    is_visit_settled: bool,
    actor_user=None,
    actor_employee=None,
):
    """
    Processes an Accounting payment event in WorkflowOrchestrator.
    Never creates or modifies Payment/Transaction records.
    Only completes the visit's billing_settlement task when all non-VOIDED
    visit invoices are PAID (and at least one non-VOIDED invoice exists).
    """
    wf = WorkflowInstance.objects.filter(
        hospital_id=hospital_id,
        patient_visit_id=patient_visit_id,
    ).first()

    def _handler(event, workflow):
        if workflow is None or not event.payload.get("is_visit_settled"):
            return

        billing_task = (
            WorkflowTask.objects.select_for_update()
            .filter(
                workflow=workflow,
                task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            )
            .first()
        )
        if billing_task is not None and billing_task.status in (
            WorkflowTask.Status.READY,
            WorkflowTask.Status.IN_PROGRESS,
        ):
            WorkflowOrchestrator.complete_task(
                billing_task.id,
                actor_user=actor_user,
                actor_employee=actor_employee,
                reason="All active visit invoices settled.",
                check_completion=False,
            )

        WorkflowOrchestrator.try_complete_visit(workflow.id)

    return WorkflowOrchestrator.handle_event(
        hospital_id=hospital_id,
        event_type="accounting.payment_recorded",
        idempotency_key=f"accounting.payment_recorded:{payment_id}",
        source_department=DepartmentType.ACCOUNTING,
        source_object_id=payment_id,
        workflow_id=wf.id if wf else None,
        patient_visit_id=patient_visit_id,
        payload={
            "invoice_id": str(invoice_id),
            "payment_id": str(payment_id),
            "patient_visit_id": str(patient_visit_id),
            "is_visit_settled": bool(is_visit_settled),
        },
        handler=_handler,
    )


def on_invoice_voided(
    *,
    hospital_id,
    patient_visit_id,
    invoice_id,
    is_visit_settled: bool,
    reason: str = "",
    actor_user=None,
    actor_employee=None,
):
    """
    Processes an Accounting invoice-void event in WorkflowOrchestrator.
    When voiding an unpaid invoice leaves all remaining non-VOIDED invoices PAID
    (and at least one non-VOIDED invoice exists), completes the visit's
    billing_settlement task and re-evaluates visit completion.
    """
    wf = WorkflowInstance.objects.filter(
        hospital_id=hospital_id,
        patient_visit_id=patient_visit_id,
    ).first()

    def _handler(event, workflow):
        if workflow is None or not event.payload.get("is_visit_settled"):
            return

        billing_task = (
            WorkflowTask.objects.select_for_update()
            .filter(
                workflow=workflow,
                task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            )
            .first()
        )
        if billing_task is not None and billing_task.status in (
            WorkflowTask.Status.READY,
            WorkflowTask.Status.IN_PROGRESS,
        ):
            WorkflowOrchestrator.complete_task(
                billing_task.id,
                actor_user=actor_user,
                actor_employee=actor_employee,
                reason=reason or "All remaining active visit invoices settled after void.",
                check_completion=False,
            )

        WorkflowOrchestrator.try_complete_visit(workflow.id)

    return WorkflowOrchestrator.handle_event(
        hospital_id=hospital_id,
        event_type="accounting.invoice_voided",
        idempotency_key=f"accounting.invoice_voided:{invoice_id}",
        source_department=DepartmentType.ACCOUNTING,
        source_object_id=invoice_id,
        workflow_id=wf.id if wf else None,
        patient_visit_id=patient_visit_id,
        payload={
            "invoice_id": str(invoice_id),
            "patient_visit_id": str(patient_visit_id),
            "is_visit_settled": bool(is_visit_settled),
            **({"reason": reason.strip()} if isinstance(reason, str) and reason.strip() else {}),
        },
        handler=_handler,
    )


def on_invoice_settled(
    *,
    hospital_id,
    patient_visit_id,
    invoice_id,
    is_visit_settled: bool,
    reason: str = "",
    actor_user=None,
    actor_employee=None,
):
    """
    Processes a zero-total invoice settled directly upon issuance.
    When all non-VOIDED visit invoices are PAID (and at least one exists),
    completes the visit's billing_settlement task and re-evaluates visit completion.
    """
    wf = WorkflowInstance.objects.filter(
        hospital_id=hospital_id,
        patient_visit_id=patient_visit_id,
    ).first()

    def _handler(event, workflow):
        if workflow is None or not event.payload.get("is_visit_settled"):
            return

        billing_task = (
            WorkflowTask.objects.select_for_update()
            .filter(
                workflow=workflow,
                task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT,
            )
            .first()
        )
        if billing_task is not None and billing_task.status in (
            WorkflowTask.Status.READY,
            WorkflowTask.Status.IN_PROGRESS,
        ):
            WorkflowOrchestrator.complete_task(
                billing_task.id,
                actor_user=actor_user,
                actor_employee=actor_employee,
                reason=reason or "All active visit invoices settled (zero-total invoice).",
                check_completion=False,
            )

        WorkflowOrchestrator.try_complete_visit(workflow.id)

    return WorkflowOrchestrator.handle_event(
        hospital_id=hospital_id,
        event_type="accounting.invoice_settled",
        idempotency_key=f"accounting.invoice_settled:{invoice_id}",
        source_department=DepartmentType.ACCOUNTING,
        source_object_id=invoice_id,
        workflow_id=wf.id if wf else None,
        patient_visit_id=patient_visit_id,
        payload={
            "invoice_id": str(invoice_id),
            "patient_visit_id": str(patient_visit_id),
            "is_visit_settled": bool(is_visit_settled),
            **({"reason": reason.strip()} if isinstance(reason, str) and reason.strip() else {}),
        },
        handler=_handler,
    )
