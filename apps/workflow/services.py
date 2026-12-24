from collections import deque

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.models import DepartmentType
from apps.patients.models import PatientVisit
from apps.workflow.models import (
    WorkflowDependency,
    WorkflowEvent,
    WorkflowInstance,
    WorkflowTask,
    WorkflowTransition,
)
from apps.workflow.permissions import authorize_management_override
from apps.workflow.registry import validate_department_reference


class DependencyService:
    """
    Manages DAG task dependencies with strict WorkflowInstance-first locking
    and cycle detection.
    """

    @staticmethod
    @transaction.atomic
    def add_dependency(
        *,
        workflow_id,
        task_id,
        depends_on_task_id,
        is_blocking: bool = True,
    ) -> WorkflowDependency:
        if str(task_id) == str(depends_on_task_id):
            raise ValidationError({"depends_on_task": "A task cannot depend on itself."})

        # Global lock order: WorkflowInstance -> WorkflowTask (ordered by id)
        workflow = WorkflowInstance.objects.select_for_update().get(pk=workflow_id)

        ordered_ids = sorted([str(task_id), str(depends_on_task_id)])
        locked_tasks = {
            str(t.id): t
            for t in WorkflowTask.objects.select_for_update()
            .filter(id__in=ordered_ids)
            .order_by("id")
        }

        task = locked_tasks.get(str(task_id))
        depends_on_task = locked_tasks.get(str(depends_on_task_id))
        if not task or not depends_on_task:
            raise ValidationError("Both task and prerequisite task must exist.")

        if task.workflow_id != workflow.id or depends_on_task.workflow_id != workflow.id:
            raise ValidationError("Both tasks must belong to the same WorkflowInstance.")

        if task.hospital_id != workflow.hospital_id or depends_on_task.hospital_id != workflow.hospital_id:
            raise ValidationError("Both tasks must belong to the same hospital.")

        # Cycle detection under WorkflowInstance lock (BFS from depends_on_task -> existing prerequisites)
        if DependencyService._would_create_cycle(workflow.id, task.id, depends_on_task.id):
            raise ValidationError({"depends_on_task": "Adding this dependency would create a circular dependency."})

        dep, created = WorkflowDependency.objects.get_or_create(
            task=task,
            depends_on_task=depends_on_task,
            defaults={
                "hospital": workflow.hospital,
                "workflow": workflow,
                "is_blocking": is_blocking,
            },
        )
        if not created and dep.is_blocking != is_blocking:
            dep.is_blocking = is_blocking
            dep.save(update_fields=["is_blocking"])

        if is_blocking and not DependencyService.is_prerequisite_satisfied(depends_on_task):
            if task.status == WorkflowTask.Status.READY:
                old_status = task.status
                task.status = WorkflowTask.Status.PENDING
                task.save(update_fields=["status", "updated_at"])
                WorkflowTransition.objects.create(
                    hospital=workflow.hospital,
                    workflow=workflow,
                    task=task,
                    from_status=old_status,
                    to_status=WorkflowTask.Status.PENDING,
                    reason="Waiting on blocking dependency.",
                )

        return dep

    @staticmethod
    def _would_create_cycle(workflow_id, task_id, depends_on_task_id) -> bool:
        """
        If `task_id` is reachable by walking existing prerequisites starting from
        `depends_on_task_id`, then adding `task_id -> depends_on_task_id` creates a cycle.
        """
        edges = {}
        for t_id, dep_id in WorkflowDependency.objects.filter(workflow_id=workflow_id).values_list(
            "task_id", "depends_on_task_id"
        ):
            edges.setdefault(t_id, []).append(dep_id)

        visited = set()
        queue = deque([depends_on_task_id])
        while queue:
            current = queue.popleft()
            if current == task_id:
                return True
            if current in visited:
                continue
            visited.add(current)
            for nxt in edges.get(current, ()):
                if nxt not in visited:
                    queue.append(nxt)
        return False

    @staticmethod
    def is_prerequisite_satisfied(prereq_task: WorkflowTask) -> bool:
        if prereq_task.status == WorkflowTask.Status.COMPLETED:
            return True
        if prereq_task.status == WorkflowTask.Status.CANCELLED:
            return (not prereq_task.is_required) or prereq_task.override_approved
        return False

    @staticmethod
    def has_unmet_blocking_dependencies(task: WorkflowTask) -> bool:
        blocking_deps = (
            WorkflowDependency.objects.filter(task=task, is_blocking=True)
            .select_related("depends_on_task")
            .order_by("id")
        )
        return any(not DependencyService.is_prerequisite_satisfied(dep.depends_on_task) for dep in blocking_deps)

    @staticmethod
    def promote_ready_dependents(workflow: WorkflowInstance, prerequisite_task: WorkflowTask):
        """
        When a prerequisite task completes (or is non-blockingly cancelled),
        promote any `pending` dependent tasks whose blocking dependencies are now all met.
        """
        dependent_ids = list(
            WorkflowDependency.objects.filter(
                workflow=workflow,
                depends_on_task=prerequisite_task,
                is_blocking=True,
            )
            .values_list("task_id", flat=True)
        )
        if not dependent_ids:
            return

        dependent_tasks = list(
            WorkflowTask.objects.select_for_update()
            .filter(id__in=dependent_ids, status=WorkflowTask.Status.PENDING)
            .order_by("id")
        )
        for dep_task in dependent_tasks:
            if not DependencyService.has_unmet_blocking_dependencies(dep_task):
                old_status = dep_task.status
                dep_task.status = WorkflowTask.Status.READY
                dep_task.save(update_fields=["status", "updated_at"])
                WorkflowTransition.objects.create(
                    hospital=workflow.hospital,
                    workflow=workflow,
                    task=dep_task,
                    from_status=old_status,
                    to_status=WorkflowTask.Status.READY,
                    reason="All blocking dependencies satisfied.",
                )


class WorkflowOrchestrator:
    """
    Central workflow orchestration engine.
    Enforces global lock order:
    WorkflowInstance -> PatientVisit -> Consultation -> Appointment -> WorkflowTask -> WorkflowDependency.
    """

    @staticmethod
    @transaction.atomic
    def ensure_workflow_for_visit(patient_visit: PatientVisit) -> WorkflowInstance:
        existing = WorkflowInstance.objects.select_for_update().filter(patient_visit=patient_visit).first()
        if existing:
            return existing

        try:
            with transaction.atomic():
                wf = WorkflowInstance.objects.create(
                    hospital=patient_visit.hospital,
                    patient_visit=patient_visit,
                    patient=patient_visit.patient,
                    status=WorkflowInstance.Status.ACTIVE,
                )
                WorkflowTransition.objects.create(
                    hospital=patient_visit.hospital,
                    workflow=wf,
                    from_status="",
                    to_status=WorkflowInstance.Status.ACTIVE,
                    reason="Workflow initialized for patient visit.",
                )
        except IntegrityError:
            pass

        return WorkflowInstance.objects.select_for_update().get(patient_visit=patient_visit)

    @staticmethod
    @transaction.atomic
    def create_task(
        *,
        workflow: WorkflowInstance,
        department_type: str,
        task_type: str,
        idempotency_key: str,
        title: str = "",
        is_required: bool = True,
        assigned_employee=None,
        reference_model: str = "",
        reference_id=None,
        initial_status: str = WorkflowTask.Status.READY,
        metadata: dict | None = None,
    ) -> tuple[WorkflowTask, bool]:
        if workflow.status != WorkflowInstance.Status.ACTIVE:
            raise ValidationError(f"Cannot create tasks on a {workflow.status} workflow.")

        if assigned_employee and assigned_employee.hospital_id != workflow.hospital_id:
            raise ValidationError({"assigned_employee": "Assigned employee must belong to the same hospital."})

        if reference_model or reference_id:
            validate_department_reference(
                reference_model=reference_model,
                reference_id=reference_id,
                hospital_id=workflow.hospital_id,
                patient_visit_id=workflow.patient_visit_id,
                department_type=department_type,
            )

        existing = WorkflowTask.objects.filter(workflow=workflow, idempotency_key=idempotency_key).first()
        if existing:
            return existing, False

        try:
            with transaction.atomic():
                task = WorkflowTask.objects.create(
                    hospital=workflow.hospital,
                    workflow=workflow,
                    patient_visit=workflow.patient_visit,
                    department_type=department_type,
                    task_type=task_type,
                    idempotency_key=idempotency_key,
                    title=title,
                    status=initial_status,
                    is_required=is_required,
                    assigned_employee=assigned_employee,
                    reference_model=reference_model,
                    reference_id=reference_id,
                    metadata=metadata or {},
                )
                WorkflowTransition.objects.create(
                    hospital=workflow.hospital,
                    workflow=workflow,
                    task=task,
                    from_status="",
                    to_status=initial_status,
                    reason="Task created.",
                )
                return task, True
        except IntegrityError:
            existing = WorkflowTask.objects.get(workflow=workflow, idempotency_key=idempotency_key)
            return existing, False

    @staticmethod
    @transaction.atomic
    def start_task(task_id, *, actor_user=None, actor_employee=None, assigned_employee=None) -> WorkflowTask:
        task_ref = WorkflowTask.objects.select_related("workflow").get(pk=task_id)
        workflow = WorkflowInstance.objects.select_for_update().get(pk=task_ref.workflow_id)
        PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)
        task = WorkflowTask.objects.select_for_update().get(pk=task_id)

        if workflow.status != WorkflowInstance.Status.ACTIVE:
            raise ValidationError(f"Cannot start task on a {workflow.status} workflow.")

        if task.status == WorkflowTask.Status.IN_PROGRESS:
            return task

        if task.status not in (WorkflowTask.Status.PENDING, WorkflowTask.Status.READY):
            raise ValidationError({"status": f"Cannot start task from status '{task.status}'."})

        if DependencyService.has_unmet_blocking_dependencies(task):
            raise ValidationError({"status": "Cannot start task while required dependencies are incomplete."})

        old_status = task.status
        task.status = WorkflowTask.Status.IN_PROGRESS
        if not task.started_at:
            task.started_at = timezone.now()
        update_fields = ["status", "started_at", "updated_at"]
        if assigned_employee is not None:
            if assigned_employee.hospital_id != workflow.hospital_id:
                raise ValidationError({"assigned_employee": "Assigned employee must belong to the same hospital."})
            task.assigned_employee = assigned_employee
            update_fields.append("assigned_employee")
        task.save(update_fields=update_fields)

        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            task=task,
            actor_user=actor_user,
            actor_employee=actor_employee,
            from_status=old_status,
            to_status=WorkflowTask.Status.IN_PROGRESS,
            reason="Task started.",
        )
        return task

    @staticmethod
    @transaction.atomic
    def complete_task(
        task_id,
        *,
        actor_user=None,
        actor_employee=None,
        reason: str = "Task completed.",
        check_completion: bool = True,
    ) -> WorkflowTask:
        task_ref = WorkflowTask.objects.select_related("workflow").get(pk=task_id)
        workflow = WorkflowInstance.objects.select_for_update().get(pk=task_ref.workflow_id)
        PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)
        task = WorkflowTask.objects.select_for_update().get(pk=task_id)

        if task.status == WorkflowTask.Status.COMPLETED:
            return task

        if task.status not in (WorkflowTask.Status.READY, WorkflowTask.Status.IN_PROGRESS):
            raise ValidationError({"status": f"Cannot complete task from status '{task.status}'."})

        if DependencyService.has_unmet_blocking_dependencies(task):
            raise ValidationError({"status": "Cannot complete task while required dependencies are incomplete."})

        old_status = task.status
        task.status = WorkflowTask.Status.COMPLETED
        if not task.completed_at:
            task.completed_at = timezone.now()
        task.save(update_fields=["status", "completed_at", "updated_at"])

        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            task=task,
            actor_user=actor_user,
            actor_employee=actor_employee,
            from_status=old_status,
            to_status=WorkflowTask.Status.COMPLETED,
            reason=reason,
        )

        DependencyService.promote_ready_dependents(workflow, task)
        if check_completion:
            WorkflowOrchestrator.try_complete_visit(workflow.id)
        return task

    @staticmethod
    @transaction.atomic
    def cancel_task(task_id, *, actor_user=None, actor_employee=None, reason: str = "Task cancelled.") -> WorkflowTask:
        task_ref = WorkflowTask.objects.select_related("workflow").get(pk=task_id)
        workflow = WorkflowInstance.objects.select_for_update().get(pk=task_ref.workflow_id)
        PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)
        task = WorkflowTask.objects.select_for_update().get(pk=task_id)

        if task.status == WorkflowTask.Status.CANCELLED:
            return task

        if task.status == WorkflowTask.Status.COMPLETED:
            raise ValidationError({"status": "Cannot cancel an already completed task."})

        old_status = task.status
        task.status = WorkflowTask.Status.CANCELLED
        task.cancelled_at = timezone.now()
        task.override_approved = False
        task.save(update_fields=["status", "cancelled_at", "override_approved", "updated_at"])

        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            task=task,
            actor_user=actor_user,
            actor_employee=actor_employee,
            from_status=old_status,
            to_status=WorkflowTask.Status.CANCELLED,
            is_override=False,
            reason=reason,
        )

        if not task.is_required:
            DependencyService.promote_ready_dependents(workflow, task)
            WorkflowOrchestrator.try_complete_visit(workflow.id)

        return task

    @staticmethod
    @transaction.atomic
    def fail_task(task_id, *, error_message: str = "Task failed.", actor_user=None, actor_employee=None) -> WorkflowTask:
        task_ref = WorkflowTask.objects.select_related("workflow").get(pk=task_id)
        workflow = WorkflowInstance.objects.select_for_update().get(pk=task_ref.workflow_id)
        PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)
        task = WorkflowTask.objects.select_for_update().get(pk=task_id)

        if task.status in (WorkflowTask.Status.COMPLETED, WorkflowTask.Status.CANCELLED):
            raise ValidationError({"status": f"Cannot mark a {task.status} task as failed."})

        old_status = task.status
        task.status = WorkflowTask.Status.FAILED
        task.save(update_fields=["status", "updated_at"])

        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            task=task,
            actor_user=actor_user,
            actor_employee=actor_employee,
            from_status=old_status,
            to_status=WorkflowTask.Status.FAILED,
            reason=error_message,
        )
        return task

    @staticmethod
    @transaction.atomic
    def override_cancel_task(task_id, *, actor_user, hospital_id, reason: str) -> WorkflowTask:
        if not reason or not reason.strip():
            raise ValidationError({"reason": "An override reason is required."})

        actor_employee = authorize_management_override(actor_user, hospital_id)

        task_ref = WorkflowTask.objects.select_related("workflow").get(pk=task_id, hospital_id=hospital_id)
        workflow = WorkflowInstance.objects.select_for_update().get(pk=task_ref.workflow_id)
        PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)
        task = WorkflowTask.objects.select_for_update().get(pk=task_id)

        if workflow.status != WorkflowInstance.Status.ACTIVE:
            raise ValidationError(f"Cannot override a {workflow.status} workflow.")
        if task.status == WorkflowTask.Status.COMPLETED:
            raise ValidationError({"status": "Cannot override-cancel an already completed task."})

        old_status = task.status
        task.status = WorkflowTask.Status.CANCELLED
        task.cancelled_at = timezone.now()
        task.override_approved = True
        task.save(update_fields=["status", "cancelled_at", "override_approved", "updated_at"])

        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            task=task,
            actor_user=actor_user,
            actor_employee=actor_employee,
            from_status=old_status,
            to_status=WorkflowTask.Status.CANCELLED,
            is_override=True,
            reason=reason.strip(),
        )

        DependencyService.promote_ready_dependents(workflow, task)
        WorkflowOrchestrator.try_complete_visit(workflow.id)
        return task

    @staticmethod
    @transaction.atomic
    def override_unblock_task(task_id, *, actor_user, hospital_id, reason: str) -> WorkflowTask:
        if not reason or not reason.strip():
            raise ValidationError({"reason": "An override reason is required."})

        actor_employee = authorize_management_override(actor_user, hospital_id)

        task_ref = WorkflowTask.objects.select_related("workflow").get(pk=task_id, hospital_id=hospital_id)
        workflow = WorkflowInstance.objects.select_for_update().get(pk=task_ref.workflow_id)
        PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)
        task = WorkflowTask.objects.select_for_update().get(pk=task_id)

        if workflow.status != WorkflowInstance.Status.ACTIVE:
            raise ValidationError(f"Cannot unblock task on a {workflow.status} workflow.")
        if task.status not in (WorkflowTask.Status.BLOCKED, WorkflowTask.Status.FAILED, WorkflowTask.Status.PENDING):
            raise ValidationError({"status": f"Cannot unblock task from status '{task.status}'."})

        old_status = task.status
        task.status = WorkflowTask.Status.READY
        task.override_approved = True
        task.save(update_fields=["status", "override_approved", "updated_at"])

        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            task=task,
            actor_user=actor_user,
            actor_employee=actor_employee,
            from_status=old_status,
            to_status=WorkflowTask.Status.READY,
            is_override=True,
            reason=reason.strip(),
        )
        return task

    @staticmethod
    @transaction.atomic
    def override_force_complete_workflow(workflow_id, *, actor_user, hospital_id, reason: str) -> WorkflowInstance:
        if not reason or not reason.strip():
            raise ValidationError({"reason": "An override reason is required."})

        actor_employee = authorize_management_override(actor_user, hospital_id)

        workflow = WorkflowInstance.objects.select_for_update().get(pk=workflow_id, hospital_id=hospital_id)
        visit = PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)

        if workflow.status != WorkflowInstance.Status.ACTIVE:
            raise ValidationError(f"Cannot force-complete a {workflow.status} workflow.")

        clean_reason = reason.strip()
        now = timezone.now()
        open_tasks = list(
            WorkflowTask.objects.select_for_update()
            .filter(workflow=workflow)
            .exclude(status=WorkflowTask.Status.COMPLETED)
            .order_by("id")
        )
        for t in open_tasks:
            if t.status == WorkflowTask.Status.CANCELLED and t.override_approved:
                continue
            old_t_status = t.status
            t.status = WorkflowTask.Status.CANCELLED
            t.cancelled_at = now
            t.override_approved = True
            t.save(update_fields=["status", "cancelled_at", "override_approved", "updated_at"])
            WorkflowTransition.objects.create(
                hospital=workflow.hospital,
                workflow=workflow,
                task=t,
                actor_user=actor_user,
                actor_employee=actor_employee,
                from_status=old_t_status,
                to_status=WorkflowTask.Status.CANCELLED,
                is_override=True,
                reason=clean_reason,
            )

        old_wf_status = workflow.status
        workflow.status = WorkflowInstance.Status.COMPLETED
        workflow.completed_at = now
        workflow.save(update_fields=["status", "completed_at", "updated_at"])
        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            actor_user=actor_user,
            actor_employee=actor_employee,
            from_status=old_wf_status,
            to_status=WorkflowInstance.Status.COMPLETED,
            is_override=True,
            reason=clean_reason,
        )

        if visit.status != PatientVisit.Status.CANCELLED:
            visit.status = PatientVisit.Status.COMPLETED
            visit.save(update_fields=["status", "updated_at"])

        return workflow

    @staticmethod
    @transaction.atomic
    def try_complete_visit(workflow_id) -> bool:
        """
        Sole authority for transitioning PatientVisit.status -> COMPLETED.
        Idempotent when already completed or cancelled.
        """
        workflow = WorkflowInstance.objects.select_for_update().get(pk=workflow_id)
        visit = PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)

        if workflow.status == WorkflowInstance.Status.COMPLETED:
            if visit.status not in (PatientVisit.Status.COMPLETED, PatientVisit.Status.CANCELLED):
                visit.status = PatientVisit.Status.COMPLETED
                visit.save(update_fields=["status", "updated_at"])
            return True

        if workflow.status == WorkflowInstance.Status.CANCELLED or visit.status == PatientVisit.Status.CANCELLED:
            return False

        tasks = list(
            WorkflowTask.objects.select_for_update()
            .filter(workflow=workflow)
            .order_by("id")
        )
        if not tasks:
            return False

        incomplete_states = {
            WorkflowTask.Status.PENDING,
            WorkflowTask.Status.READY,
            WorkflowTask.Status.IN_PROGRESS,
            WorkflowTask.Status.BLOCKED,
            WorkflowTask.Status.FAILED,
        }
        for t in tasks:
            if t.status in incomplete_states:
                return False
            if t.status == WorkflowTask.Status.CANCELLED and t.is_required:
                has_audit_override = t.override_approved and WorkflowTransition.objects.filter(
                    workflow=workflow,
                    task=t,
                    to_status=WorkflowTask.Status.CANCELLED,
                    is_override=True,
                ).exists()
                if not has_audit_override:
                    return False

        old_status = workflow.status
        workflow.status = WorkflowInstance.Status.COMPLETED
        workflow.completed_at = timezone.now()
        workflow.save(update_fields=["status", "completed_at", "updated_at"])

        WorkflowTransition.objects.create(
            hospital=workflow.hospital,
            workflow=workflow,
            from_status=old_status,
            to_status=WorkflowInstance.Status.COMPLETED,
            reason="All required workflow tasks satisfied.",
        )

        visit.status = PatientVisit.Status.COMPLETED
        visit.save(update_fields=["status", "updated_at"])
        return True

    @staticmethod
    @transaction.atomic
    def checkout_visit(
        patient_visit_id,
        *,
        actor_user=None,
        actor_employee=None,
        reason: str = "Clinic checkout completed.",
    ) -> PatientVisit:
        """
        Receptionist-controlled explicit clinic checkout gate.
        Canonical lock ordering: WorkflowInstance -> PatientVisit -> WorkflowTask -> Accounting RLS.
        Blocks checkout if any required clinical/billing task is incomplete or if active
        visit invoices remain unsettled (unless billing was audit-overridden).
        Completes CLINIC_CHECKOUT and delegates final visit completion to try_complete_visit().
        """
        from apps.accounting.rls import accounting_rls_context
        from apps.accounting.services import _is_visit_billing_settled

        workflow = (
            WorkflowInstance.objects.select_for_update()
            .filter(patient_visit_id=patient_visit_id)
            .first()
        )
        visit = PatientVisit.objects.select_for_update().get(pk=patient_visit_id)

        if visit.status == PatientVisit.Status.CANCELLED:
            raise ValidationError({"status": "Cannot checkout a cancelled patient visit."})
        if visit.status == PatientVisit.Status.COMPLETED:
            raise ValidationError({"status": "Patient visit is already checked out and completed."})

        if workflow is None:
            raise ValidationError({"workflow": "No active workflow exists for this patient visit."})
        if workflow.status == WorkflowInstance.Status.CANCELLED:
            raise ValidationError({"workflow": "Cannot checkout a cancelled workflow."})
        if workflow.status == WorkflowInstance.Status.COMPLETED:
            raise ValidationError({"status": "Patient visit workflow is already completed."})

        tasks = list(
            WorkflowTask.objects.select_for_update()
            .filter(workflow=workflow)
            .order_by("id")
        )

        checkout_task = next(
            (t for t in tasks if t.task_type == WorkflowTask.TaskType.CLINIC_CHECKOUT),
            None,
        )
        if checkout_task is None:
            checkout_task, _ = WorkflowOrchestrator.create_task(
                workflow=workflow,
                department_type=DepartmentType.CLINICAL,
                task_type=WorkflowTask.TaskType.CLINIC_CHECKOUT,
                idempotency_key=f"clinic_checkout:{visit.id}",
                title=f"Clinic Checkout - {visit.patient.full_name}",
                is_required=True,
                initial_status=WorkflowTask.Status.READY,
            )
            checkout_task = WorkflowTask.objects.select_for_update().get(pk=checkout_task.pk)
        elif checkout_task.status == WorkflowTask.Status.COMPLETED:
            raise ValidationError({"status": "Clinic checkout has already been completed for this visit."})

        incomplete_states = {
            WorkflowTask.Status.PENDING,
            WorkflowTask.Status.READY,
            WorkflowTask.Status.IN_PROGRESS,
            WorkflowTask.Status.BLOCKED,
            WorkflowTask.Status.FAILED,
        }
        billing_task = None
        for t in tasks:
            if t.id == checkout_task.id:
                continue
            if t.task_type == WorkflowTask.TaskType.BILLING_SETTLEMENT:
                billing_task = t
            if t.status in incomplete_states:
                raise ValidationError({
                    "tasks": f"Cannot checkout while '{t.title or t.task_type}' is '{t.status}'."
                })
            if t.status == WorkflowTask.Status.CANCELLED and t.is_required:
                has_audit_override = t.override_approved and WorkflowTransition.objects.filter(
                    workflow=workflow,
                    task=t,
                    to_status=WorkflowTask.Status.CANCELLED,
                    is_override=True,
                ).exists()
                if not has_audit_override:
                    raise ValidationError({
                        "tasks": f"Cannot checkout while required task '{t.title or t.task_type}' is cancelled."
                    })

        billing_overridden = (
            billing_task is not None
            and billing_task.status == WorkflowTask.Status.CANCELLED
            and billing_task.override_approved
        )
        if not billing_overridden:
            with accounting_rls_context(visit.hospital_id):
                if not _is_visit_billing_settled(visit.hospital_id, visit.id):
                    raise ValidationError({
                        "billing": "Cannot checkout while visit invoices remain unpaid, unissued, or missing."
                    })

        WorkflowOrchestrator.complete_task(
            checkout_task.id,
            actor_user=actor_user,
            actor_employee=actor_employee,
            reason=reason,
            check_completion=True,
        )
        visit.refresh_from_db()
        return visit

    @staticmethod
    @transaction.atomic
    def cancel_visit(
        patient_visit_id,
        *,
        actor_user=None,
        actor_employee=None,
        reason: str,
    ) -> PatientVisit:
        """
        Atomically cancels a PatientVisit, its active WorkflowInstance, all open
        WorkflowTasks, and any linked non-terminal Appointments.
        Canonical lock ordering: WorkflowInstance -> PatientVisit -> TestOrder -> TestOrderItem -> WorkflowTask -> Appointment.
        Blocks cancellation if protected clinical or financial activity exists.
        """
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError({"reason": "Cancellation reason must be a non-empty string."})
        clean_reason = reason.strip()

        from apps.accounting.models import Invoice, InvoiceStatus
        from apps.accounting.rls import accounting_rls_context
        from apps.clinic.models import Appointment, Consultation
        from apps.diagnostic.models import DiagnosticReport, TestOrder, TestOrderItem, TestResult
        from apps.pharmacy.models import MedicineSale

        workflow = (
            WorkflowInstance.objects.select_for_update()
            .filter(patient_visit_id=patient_visit_id)
            .first()
        )
        visit = PatientVisit.objects.select_for_update().get(pk=patient_visit_id)

        if visit.status == PatientVisit.Status.COMPLETED:
            raise ValidationError({"status": "Cannot cancel a completed patient visit."})
        if visit.status == PatientVisit.Status.CANCELLED:
            raise ValidationError({"status": "Patient visit is already cancelled."})

        if workflow is not None:
            if workflow.status == WorkflowInstance.Status.COMPLETED:
                raise ValidationError({"workflow": "Cannot cancel a completed workflow."})
            if workflow.status == WorkflowInstance.Status.CANCELLED:
                raise ValidationError({"workflow": "Workflow is already cancelled."})

        # Protected clinical & financial activity guards
        if Consultation.objects.filter(
            hospital_id=visit.hospital_id,
            patient_visit_id=visit.id,
            status__in=[Consultation.Status.IN_PROGRESS, Consultation.Status.COMPLETED],
        ).exists():
            raise ValidationError({
                "status": "Cannot cancel a patient visit that has an active or completed consultation."
            })

        if MedicineSale.objects.filter(
            hospital_id=visit.hospital_id,
            prescription__consultation__patient_visit_id=visit.id,
            status=MedicineSale.Status.COMPLETED,
        ).exists():
            raise ValidationError({
                "status": "Cannot cancel a patient visit with completed pharmacy sales."
            })

        with accounting_rls_context(visit.hospital_id):
            if (
                Invoice.objects.filter(
                    hospital_id=visit.hospital_id,
                    patient_visit_id=visit.id,
                )
                .exclude(status=InvoiceStatus.VOIDED)
                .exists()
            ):
                raise ValidationError({
                    "billing": (
                        "Cannot cancel a patient visit while non-voided invoices exist. "
                        "Void unpaid invoices or settle financial records first."
                    )
                })

        if (
            DiagnosticReport.objects.filter(
                hospital_id=visit.hospital_id,
                test_order__patient_visit_id=visit.id,
            )
            .filter(
                Q(status=DiagnosticReport.Status.VERIFIED)
                | Q(released_at__isnull=False)
            )
            .exists()
        ):
            raise ValidationError({
                "diagnostic": "Cannot cancel a patient visit with a verified or released diagnostic report."
            })

        if TestOrder.objects.filter(
            hospital_id=visit.hospital_id,
            patient_visit_id=visit.id,
            status=TestOrder.Status.COMPLETED,
        ).exists():
            raise ValidationError({
                "diagnostic": "Cannot cancel a patient visit with a completed diagnostic test order."
            })

        if TestResult.objects.filter(
            hospital_id=visit.hospital_id,
            test_order_item__test_order__patient_visit_id=visit.id,
        ).exists():
            raise ValidationError({
                "diagnostic": "Cannot cancel a patient visit after diagnostic test results have been entered."
            })

        open_orders = list(
            TestOrder.objects.select_for_update()
            .filter(
                hospital_id=visit.hospital_id,
                patient_visit_id=visit.id,
            )
            .exclude(status__in=[TestOrder.Status.COMPLETED, TestOrder.Status.CANCELLED])
            .order_by("id")
        )
        if open_orders:
            open_order_ids = [o.id for o in open_orders]
            open_items = list(
                TestOrderItem.objects.select_for_update()
                .filter(
                    hospital_id=visit.hospital_id,
                    test_order_id__in=open_order_ids,
                )
                .exclude(status=TestOrderItem.Status.CANCELLED)
                .order_by("id")
            )
            for item in open_items:
                item.status = TestOrderItem.Status.CANCELLED
                item.save(update_fields=["status"])
            for order in open_orders:
                order.status = TestOrder.Status.CANCELLED
                order.save(update_fields=["status"])

        tasks = []
        if workflow is not None:
            tasks = list(
                WorkflowTask.objects.select_for_update()
                .filter(workflow=workflow)
                .order_by("id")
            )

        now = timezone.now()

        for task in tasks:
            if task.status in (WorkflowTask.Status.COMPLETED, WorkflowTask.Status.CANCELLED):
                continue
            old_task_status = task.status
            task.status = WorkflowTask.Status.CANCELLED
            task.cancelled_at = now
            task.override_approved = False
            task.save(update_fields=["status", "cancelled_at", "override_approved", "updated_at"])
            WorkflowTransition.objects.create(
                hospital=workflow.hospital,
                workflow=workflow,
                task=task,
                actor_user=actor_user,
                actor_employee=actor_employee,
                from_status=old_task_status,
                to_status=WorkflowTask.Status.CANCELLED,
                is_override=False,
                reason=clean_reason,
            )

        if workflow is not None:
            old_wf_status = workflow.status
            workflow.status = WorkflowInstance.Status.CANCELLED
            workflow.cancelled_at = now
            workflow.save(update_fields=["status", "cancelled_at", "updated_at"])
            WorkflowTransition.objects.create(
                hospital=workflow.hospital,
                workflow=workflow,
                actor_user=actor_user,
                actor_employee=actor_employee,
                from_status=old_wf_status,
                to_status=WorkflowInstance.Status.CANCELLED,
                is_override=False,
                reason=clean_reason,
            )

        visit.status = PatientVisit.Status.CANCELLED
        visit.cancellation_reason = clean_reason
        visit.cancelled_at = now
        visit.save(update_fields=["status", "cancellation_reason", "cancelled_at", "updated_at"])

        linked_appointments = list(
            Appointment.objects.select_for_update()
            .filter(
                hospital_id=visit.hospital_id,
                patient_visit_id=visit.id,
            )
            .exclude(
                status__in=[
                    Appointment.Status.COMPLETED,
                    Appointment.Status.CANCELLED,
                    Appointment.Status.NO_SHOW,
                ]
            )
            .order_by("id")
        )
        for appt in linked_appointments:
            appt.status = Appointment.Status.CANCELLED
            if not appt.cancellation_reason:
                appt.cancellation_reason = clean_reason
            appt.save(update_fields=["status", "cancellation_reason", "updated_at"])

        return visit

    @staticmethod
    @transaction.atomic
    def handle_event(
        *,
        hospital_id,
        event_type: str,
        idempotency_key: str,
        source_department: str = "",
        source_object_id=None,
        workflow_id=None,
        patient_visit_id=None,
        payload: dict | None = None,
        handler=None,
    ) -> WorkflowEvent:
        """
        Savepoint-isolated synchronous event processing:
        - Locks existing WorkflowInstance -> PatientVisit if linked.
        - Deduplicates via (hospital, idempotency_key).
        - Runs `handler(event, workflow)` inside an inner savepoint so handler failures
          do not roll back a committed outer business transaction, while persisting
          status='failed', attempts+=1, and last_error on WorkflowEvent.
        """
        workflow = None
        if workflow_id:
            workflow = WorkflowInstance.objects.select_for_update().get(pk=workflow_id, hospital_id=hospital_id)
            PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)
        elif patient_visit_id:
            workflow = WorkflowInstance.objects.select_for_update().filter(
                patient_visit_id=patient_visit_id,
                hospital_id=hospital_id,
            ).first()
            PatientVisit.objects.select_for_update().get(pk=patient_visit_id, hospital_id=hospital_id)

        event = None
        try:
            with transaction.atomic():
                event = WorkflowEvent.objects.create(
                    hospital_id=hospital_id,
                    workflow=workflow,
                    event_type=event_type,
                    idempotency_key=idempotency_key,
                    source_department=source_department,
                    source_object_id=source_object_id,
                    payload=payload or {},
                    status=WorkflowEvent.Status.PENDING,
                )
        except IntegrityError:
            event = WorkflowEvent.objects.select_for_update().get(
                hospital_id=hospital_id,
                idempotency_key=idempotency_key,
            )
            if event.status == WorkflowEvent.Status.PROCESSED:
                return event

        return WorkflowOrchestrator._dispatch_event(event, workflow, handler=handler)

    @staticmethod
    @transaction.atomic
    def retry_event(event_id, *, hospital_id, handler=None) -> WorkflowEvent:
        """
        Retries a failed or pending WorkflowEvent in its own atomic transaction
        with row-level locking to prevent concurrent duplicate retries.
        """
        # Canonical lock order: WorkflowInstance -> PatientVisit -> WorkflowEvent
        wf_id = (
            WorkflowEvent.objects.filter(pk=event_id, hospital_id=hospital_id)
            .values_list("workflow_id", flat=True)
            .first()
        )
        workflow = None
        if wf_id:
            workflow = WorkflowInstance.objects.select_for_update().get(pk=wf_id)
            PatientVisit.objects.select_for_update().get(pk=workflow.patient_visit_id)

        event = WorkflowEvent.objects.select_for_update().get(pk=event_id, hospital_id=hospital_id)
        if event.status == WorkflowEvent.Status.PROCESSED:
            return event

        return WorkflowOrchestrator._dispatch_event(event, workflow, handler=handler)

    @staticmethod
    def _dispatch_event(event: WorkflowEvent, workflow: WorkflowInstance | None, *, handler=None) -> WorkflowEvent:
        try:
            with transaction.atomic():
                if handler is not None:
                    handler(event, workflow)
        except Exception as exc:
            event.status = WorkflowEvent.Status.FAILED
            event.attempts += 1
            event.last_error = str(exc)[:2000]
            event.save(update_fields=["status", "attempts", "last_error", "updated_at"])
            return event

        event.status = WorkflowEvent.Status.PROCESSED
        event.attempts += 1
        event.last_error = ""
        event.processed_at = timezone.now()
        event.save(update_fields=["status", "attempts", "last_error", "processed_at", "updated_at"])
        return event
