from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils.functional import cached_property
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission

from .models import LEGACY_CAFE_ID, Cafe, CafeMembership


class CafeContext:
    def cafe_queryset(self):
        return Cafe.objects.published()

    @cached_property
    def cafe(self):
        return get_object_or_404(self.cafe_queryset(), slug=self.kwargs["cafe_slug"])

    @property
    def cafe_id(self):
        if "cafe_slug" in self.kwargs:
            return self.cafe.pk
        return LEGACY_CAFE_ID

    @cached_property
    def cafe_role(self):
        user = self.request.user
        if "cafe_slug" in self.kwargs and user.is_authenticated and user.is_active:
            return CafeMembership.objects.filter(cafe=self.cafe, user=user).values_list("role", flat=True).first()
        return None

    @cached_property
    def can_manage_cafe(self):
        user = self.request.user
        if "cafe_slug" not in self.kwargs:
            return user.is_authenticated and user.is_active and user.is_staff
        return user.is_authenticated and user.is_active and (
            user.is_superuser or self.cafe_role in {CafeMembership.Role.OWNER, CafeMembership.Role.MANAGER}
        )

    @property
    def can_operate_cafe(self):
        return self.can_manage_cafe or self.cafe_role == CafeMembership.Role.EMPLOYEE


class CanManageCafe(BasePermission):
    def has_permission(self, request, view):
        return view.can_manage_cafe


class CanOperateCafe(BasePermission):
    def has_permission(self, request, view):
        return view.can_operate_cafe


class CanManageSubscription(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and user.is_active and (
            user.is_superuser or subscription_cafes_for(user).filter(pk=view.cafe.pk).exists()
        )


def subscription_cafes_for(user):
    if not user.is_authenticated or not user.is_active:
        return Cafe.objects.none()
    if user.is_superuser:
        return Cafe.objects.all()
    return Cafe.objects.filter(memberships__user=user, memberships__role=CafeMembership.Role.OWNER)


def save_with_unique_constraint(serializer, constraint_name, field, **kwargs):
    try:
        with transaction.atomic():
            serializer.save(**kwargs)
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, 'diag', None), 'constraint_name', None)
        if constraint == constraint_name:
            raise ValidationError({field: 'This value is already used in this café.'}) from exc
        raise
