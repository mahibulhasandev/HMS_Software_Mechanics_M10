from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver


def _refresh(invoice_id, hospital_id):
    if invoice_id and hospital_id:
        def _run_sync():
            from .services import sync_reports_for_invoice
            sync_reports_for_invoice(invoice_id, hospital_id)

        transaction.on_commit(_run_sync)


@receiver(post_save, sender="accounting.Invoice", dispatch_uid="diagnostic_refresh_after_invoice_save")
@receiver(post_delete, sender="accounting.Invoice", dispatch_uid="diagnostic_refresh_after_invoice_delete")
def diagnostic_refresh_after_invoice_change(sender, instance, **kwargs):
    _refresh(instance.id, instance.hospital_id)


@receiver(post_save, sender="accounting.InvoiceItem", dispatch_uid="diagnostic_refresh_after_invoice_item_save")
@receiver(post_delete, sender="accounting.InvoiceItem", dispatch_uid="diagnostic_refresh_after_invoice_item_delete")
def diagnostic_refresh_after_invoice_item_change(sender, instance, **kwargs):
    _refresh(getattr(instance, "invoice_id", None), getattr(instance, "hospital_id", None))


@receiver(post_save, sender="accounting.Payment", dispatch_uid="diagnostic_refresh_after_payment_save")
@receiver(post_delete, sender="accounting.Payment", dispatch_uid="diagnostic_refresh_after_payment_delete")
def diagnostic_refresh_after_payment_change(sender, instance, **kwargs):
    _refresh(getattr(instance, "invoice_id", None), getattr(instance, "hospital_id", None))