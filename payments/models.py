from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from cafes.models import LEGACY_CAFE_ID, Cafe
from orders.models import Order


class PaymentGatewayConfig(models.Model):
    """تنظیمات درگاه‌های پرداخت"""
    cafe = models.ForeignKey(Cafe, on_delete=models.PROTECT, default=LEGACY_CAFE_ID)
    GATEWAY_CHOICES = [
        ('zarinpal', 'زرین‌پال'),
        ('starpay', 'ستارپی'),
    ]

    gateway_name = models.CharField(max_length=50, choices=GATEWAY_CHOICES,
                                   verbose_name="نام درگاه")
    merchant_id = models.CharField(max_length=200, blank=True, verbose_name="Merchant ID")
    sandbox_merchant_id = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True, verbose_name="فعال")

    callback_url = models.URLField(verbose_name="URL بازگشت")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['cafe', 'gateway_name'], name='unique_cafe_payment_gateway')]
        verbose_name = "تنظیم درگاه پرداخت"
        verbose_name_plural = "تنظیمات درگاه‌های پرداخت"

    def validate_callback(self):
        if self.cafe_id == LEGACY_CAFE_ID:
            return
        expected = reverse('cafes:payments:transaction-callback', kwargs={'cafe_slug': self.cafe.slug})
        try:
            url = urlsplit(self.callback_url)
        except ValueError as exc:
            raise ValidationError({'callback_url': 'Enter a valid HTTPS callback URL.'}) from exc
        if (url.scheme != 'https' or not url.hostname or url.username is not None
                or url.path != expected or url.query or url.fragment):
            raise ValidationError({'callback_url': f'Use the HTTPS callback for this café: {expected}'})

    def clean(self):
        super().clean()
        if self.cafe_id and self.cafe_id != LEGACY_CAFE_ID and Cafe.objects.filter(pk=self.cafe_id).exists():
            self.validate_callback()

    def __str__(self):
        return f"{self.get_gateway_name_display()} - {'فعال' if self.is_active else 'غیرفعال'}"


class PaymentTransaction(models.Model):
    """رکورد تراکنش‌های پرداخت"""
    STATUS_CHOICES = [
        ('pending', 'درحال انتظار'),
        ('success', 'موفق'),
        ('failed', 'ناموفق'),
        ('cancelled', 'لغو شده'),
    ]

    order = models.ForeignKey(Order, on_delete=models.PROTECT,
                             related_name='payment_transactions',
                             verbose_name="سفارش")

    gateway = models.CharField(max_length=50, verbose_name="درگاه پرداخت")
    reference_id = models.CharField(
        max_length=200,
        unique=True,
        null=True,
        blank=True,
        verbose_name="شماره ارجاع درگاه",
    )

    amount = models.DecimalField(max_digits=12, decimal_places=0,
                                verbose_name="مبلغ (تومان)")

    status = models.CharField(max_length=20, choices=STATUS_CHOICES,
                             default='pending', verbose_name="وضعیت")

    gateway_merchant_id = models.CharField(max_length=200, blank=True, editable=False)
    gateway_sandbox = models.BooleanField(null=True, editable=False)

    payment_method = models.CharField(max_length=50, blank=True,
                                     verbose_name="روش پرداخت")

    # جزئیات درگاه
    gateway_response = models.JSONField(blank=True, null=True,
                                       verbose_name="پاسخ درگاه")

    # معلومات درخواست
    customer_phone = models.CharField(max_length=11, verbose_name="شماره تلفن مشتری")
    customer_email = models.EmailField(blank=True, verbose_name="ایمیل مشتری")

    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True,
                                      verbose_name="زمان تایید")
    verification_started_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="زمان شروع تأیید",
    )
    error_message = models.TextField(blank=True, verbose_name="پیام خطا")
    next_verification_at = models.DateTimeField(null=True, blank=True)
    verification_attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ['-created_at']
        verbose_name = "تراکنش پرداخت"
        verbose_name_plural = "تراکنش‌های پرداخت"
        indexes = [
            models.Index(fields=['order', '-created_at']),
            models.Index(fields=['status']),
            models.Index(fields=['status', 'next_verification_at'], name='pay_verification_due_idx'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['order'],
                condition=models.Q(status='pending'),
                name='unique_pending_payment_per_order',
            ),
        ]

    def __str__(self):
        return f"تراکنش {self.reference_id} - {self.amount} تومان"


class PaymentReservationResolution(models.Model):
    """سابقه تعیین تکلیف دستی رزرو پرداخت."""

    transaction = models.OneToOneField(
        PaymentTransaction,
        on_delete=models.PROTECT,
        related_name='reservation_resolution',
        verbose_name='تراکنش پرداخت',
    )

    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='payment_reservation_resolutions',
        verbose_name='تعیین‌کننده',
    )

    reason = models.TextField(
        verbose_name='شرح بررسی و دلیل تعیین تکلیف',
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='زمان تعیین تکلیف',
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'سابقه تعیین تکلیف رزرو پرداخت'
        verbose_name_plural = 'سوابق تعیین تکلیف رزروهای پرداخت'

    def __str__(self):
        return (
            f'تعیین تکلیف رزرو تراکنش '
            f'#{self.transaction_id}'
        )
