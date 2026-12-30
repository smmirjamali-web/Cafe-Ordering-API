from celery import shared_task
from django.utils import timezone

from .models import PaymentTransaction
from .services import verify_payment


@shared_task(ignore_result=True)
def retry_payment_verifications():
    payments = list(
        PaymentTransaction.objects.filter(
            status="pending",
            next_verification_at__lte=timezone.now(),
            verification_attempts__lt=5,
            reference_id__isnull=False,
        )
        .order_by("next_verification_at", "pk")
        .values_list("reference_id", "order__cafe_id")[:50]
    )
    for authority, cafe_id in payments:
        verify_payment(authority, cafe_id=cafe_id)
