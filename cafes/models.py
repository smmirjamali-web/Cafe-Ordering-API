from uuid import UUID, uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

LEGACY_CAFE_ID = UUID("00000000-0000-4000-8000-000000000001")
hex_color = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Enter a six-digit hex color such as #56382D.")
dns_name = RegexValidator(
    r"^(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\Z",
    "Enter a lowercase DNS hostname without a scheme or port.",
)
contact_number = RegexValidator(r"^\+?[0-9() -]{7,25}\Z", "Enter a valid contact number.")


def cafe_logo_path(cafe, filename):
    return f"cafes/{cafe.pk}/branding/{filename}"


class CafeQuerySet(models.QuerySet):
    def published(self):
        return self.filter(is_active=True).filter(
            Q(subscription_expires_at__gt=timezone.now())
            | Q(pk=LEGACY_CAFE_ID, subscription_expires_at__isnull=True)
        )


class Cafe(models.Model):
    class Font(models.TextChoices):
        VAZIRMATN = "vazirmatn", "Vazirmatn"
        NASKH = "naskh", "Naskh"
        SYSTEM = "system", "System"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=80, unique=True)
    logo = models.ImageField(upload_to=cafe_logo_path, blank=True)
    primary_color = models.CharField(max_length=7, default="#56382D", validators=[hex_color])
    accent_color = models.CharField(max_length=7, default="#D39B60", validators=[hex_color])
    background_color = models.CharField(max_length=7, default="#FFF9F2", validators=[hex_color])
    font = models.CharField(max_length=16, choices=Font, default=Font.VAZIRMATN)
    contact_phone = models.CharField(max_length=25, blank=True, validators=[contact_number])
    contact_email = models.EmailField(blank=True)
    address = models.CharField(max_length=300, blank=True)
    is_active = models.BooleanField(default=True)
    subscription_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = CafeQuerySet.as_manager()

    class Meta:
        ordering = ["name", "slug"]

    def __str__(self):
        return self.name

    def subscription_state(self, now=None):
        now = timezone.now() if now is None else now
        if not self.is_active:
            return "suspended"
        if self.pk == LEGACY_CAFE_ID and self.subscription_expires_at is None:
            return "active"
        if self.subscription_expires_at and self.subscription_expires_at > now:
            return "active"
        return "expired"


class CafeDomain(models.Model):
    cafe = models.ForeignKey(Cafe, on_delete=models.CASCADE, related_name="domains")
    hostname = models.CharField(max_length=253, unique=True, validators=[dns_name])
    is_active = models.BooleanField(default=False)

    class Meta:
        ordering = ["hostname"]

    def __str__(self):
        return self.hostname

    def clean(self):
        super().clean()
        if self.hostname in settings.CAFE_PLATFORM_HOSTS:
            raise ValidationError({"hostname": "This hostname is reserved for the platform."})


class CafeMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"
        EMPLOYEE = "employee", "Employee"

    cafe = models.ForeignKey(Cafe, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cafe_memberships")
    role = models.CharField(max_length=10, choices=Role, default=Role.MANAGER)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["cafe", "user"], name="unique_cafe_membership")]

    def __str__(self):
        return f"{self.cafe} / {self.user} ({self.role})"


class SubscriptionPlan(models.Model):
    slug = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=120)
    price_toman = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    duration_days = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(3660)],
    )
    is_active = models.BooleanField(default=True)
    max_menu_items = models.PositiveIntegerField(null=True, blank=True)
    max_tables = models.PositiveIntegerField(null=True, blank=True)
    max_staff = models.PositiveIntegerField(null=True, blank=True)
    allows_ordering = models.BooleanField(default=True)
    allows_online_payments = models.BooleanField(default=True)

    class Meta:
        ordering = ["price_toman", "slug"]
        constraints = [
            models.CheckConstraint(condition=Q(price_toman__gte=1), name="subscription_plan_positive_price"),
            models.CheckConstraint(condition=Q(duration_days__range=(1, 3660)), name="subscription_plan_valid_duration"),
        ]

    def __str__(self):
        return self.name

    def entitlements(self):
        return {
            "max_menu_items": self.max_menu_items, "max_tables": self.max_tables, "max_staff": self.max_staff,
            "allows_ordering": self.allows_ordering, "allows_online_payments": self.allows_online_payments,
        }


class SubscriptionCheckout(models.Model):
    class Status(models.TextChoices):
        INITIATING = "initiating", "Initiating"
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    cafe = models.ForeignKey(Cafe, on_delete=models.PROTECT, related_name="subscription_checkouts")
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    plan_name = models.CharField(max_length=120)
    price_toman = models.PositiveIntegerField()
    duration_days = models.PositiveSmallIntegerField()
    entitlement_snapshot = models.JSONField(default=dict, editable=False)
    status = models.CharField(max_length=12, choices=Status, default=Status.INITIATING)
    merchant_id = models.CharField(max_length=200, editable=False)
    authority = models.CharField(max_length=200, null=True, blank=True)
    gateway_reference = models.CharField(max_length=200, blank=True)
    verification_started_at = models.DateTimeField(null=True, editable=False)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "pk"]
        indexes = [models.Index(fields=["cafe", "status", "starts_at"], name="cafe_subscription_period_idx")]
        constraints = [
            models.UniqueConstraint(fields=["authority"], name="unique_subscription_authority"),
            models.UniqueConstraint(
                fields=["cafe"], condition=Q(status__in=["initiating", "pending"]),
                name="one_open_subscription_checkout_per_cafe",
            ),
            models.CheckConstraint(
                condition=(~Q(status="paid") | Q(
                    starts_at__isnull=False, ends_at__isnull=False, paid_at__isnull=False,
                    authority__isnull=False, ends_at__gt=F("starts_at"),
                ) & ~Q(gateway_reference="")), name="paid_subscription_requires_period",
            ),
        ]
