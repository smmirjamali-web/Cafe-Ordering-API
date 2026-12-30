import base64
from io import BytesIO
from secrets import token_urlsafe

import qrcode
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django_filters.rest_framework import DjangoFilterBackend, FilterSet, ModelChoiceFilter
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from cafes.access import CafeContext, CanManageCafe, CanOperateCafe, save_with_unique_constraint
from cafes.entitlements import enforce_quota

from .models import Category, MenuItem, Table
from .serializers import (
    CategorySerializer,
    MenuItemDetailSerializer,
    MenuItemSerializer,
    TableSerializer,
)


class CafeMenuAccess(CafeContext):
    def get_permissions(self):
        if self.action in {'list', 'retrieve', 'active_categories'}:
            return [AllowAny()]
        return [CanManageCafe()]

    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'cafe_id': self.cafe_id}


def categories_for_filter(request):
    if request is None:
        return Category.objects.none()
    view = request.parser_context['view']
    return Category.objects.filter(cafe_id=view.cafe_id)


class MenuItemFilter(FilterSet):
    category = ModelChoiceFilter(queryset=categories_for_filter)

    class Meta:
        model = MenuItem
        fields = ('category', 'is_available', 'is_popular')


@extend_schema(tags=['Menu'])
class CategoryViewSet(CafeMenuAccess, viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer

    def get_queryset(self):
        """
        کاربران عادی فقط دسته‌بندی‌های فعال را می‌بینند.
        Admin همه دسته‌بندی‌ها را می‌بیند.
        """
        queryset = super().get_queryset().filter(cafe_id=self.cafe_id)
        if self.action == 'active_categories' or not self.can_manage_cafe:
            queryset = queryset.filter(is_active=True)
        return queryset.annotate(items_count=Count(
            'items', filter=Q(items__is_active=True, items__is_available=True),
        )).order_by('order', 'pk')

    def perform_create(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_category_slug', 'slug', cafe_id=self.cafe_id)

    def perform_update(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_category_slug', 'slug')

    @extend_schema(responses=CategorySerializer(many=True))
    @action(
        detail=False,
        methods=['get']
    )
    def active_categories(self, request, **kwargs):
        """
        دریافت دسته‌بندی‌های فعال به همراه اقلام.
        """

        categories = self.get_queryset()
        page = self.paginate_queryset(categories)
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)

        serializer = self.get_serializer(categories, many=True)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )


@extend_schema(tags=['Menu'])
class MenuItemViewSet(CafeMenuAccess, viewsets.ModelViewSet):
    queryset = MenuItem.objects.all()
    serializer_class = MenuItemSerializer

    filter_backends = [
        DjangoFilterBackend,
        SearchFilter,
        OrderingFilter,
    ]

    filterset_class = MenuItemFilter

    search_fields = [
        'name',
        'description',
        'p_name',
        'p_description',
    ]

    ordering_fields = [
        'price',
        'name',
        'created_at',
    ]

    ordering = ['name']

    def get_queryset(self):
        """
        کاربران عادی فقط محصولات فعال و در دسترس را می‌بینند.
        Admin همه محصولات را می‌بیند.
        """

        queryset = super().get_queryset().filter(category__cafe_id=self.cafe_id).select_related('category')
        if self.can_manage_cafe:
            return queryset
        return queryset.filter(is_active=True, is_available=True, category__is_active=True)

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return MenuItemDetailSerializer

        return MenuItemSerializer

    @transaction.atomic
    def perform_create(self, serializer):
        enforce_quota(self.cafe_id, 'max_menu_items', MenuItem.objects.filter(category__cafe_id=self.cafe_id))
        serializer.save()


@extend_schema(tags=['Management - Tables'])
class TableViewSet(CafeContext, viewsets.ModelViewSet):
    queryset = Table.objects.all()
    serializer_class = TableSerializer
    permission_classes = [CanManageCafe]

    def get_permissions(self):
        if self.action == 'scan' and 'cafe_slug' in self.kwargs:
            return [AllowAny()]
        if self.action in {'list', 'retrieve', 'generate_qr'}:
            return [CanOperateCafe()]
        return super().get_permissions()

    def get_queryset(self):
        """
        فقط Admin به اطلاعات میزها دسترسی دارد.
        """

        return super().get_queryset().filter(cafe_id=self.cafe_id)

    @transaction.atomic
    def perform_create(self, serializer):
        enforce_quota(self.cafe_id, 'max_tables', Table.objects.filter(cafe_id=self.cafe_id))
        qr = {'qr_code': token_urlsafe(24)} if 'cafe_slug' in self.kwargs else {}
        save_with_unique_constraint(serializer, 'unique_cafe_table_number', 'table_number', cafe_id=self.cafe_id, **qr)

    def perform_update(self, serializer):
        save_with_unique_constraint(serializer, 'unique_cafe_table_number', 'table_number')

    @action(detail=False, methods=['get'], url_path=r'scan/(?P<token>[-\w]+)')
    def scan(self, request, token, **kwargs):
        table = get_object_or_404(self.get_queryset(), qr_code=token, is_active=True)
        return Response({'table_id': table.pk, 'table_number': table.table_number})

    @action(
        detail=True,
        methods=['get']
    )
    def generate_qr(self, request, pk=None, **kwargs):
        """
        تولید QR Code برای میز.
        فقط Admin مجاز است.
        """

        table = self.get_object()

        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )

        payload = table.qr_code
        urls = {}
        if 'cafe_slug' in self.kwargs:
            params = {'cafe_slug': self.kwargs['cafe_slug'], 'token': table.qr_code}
            payload = request.build_absolute_uri(reverse('storefront:table', kwargs=params))
            urls = {
                'storefront_url': payload,
                'scan_url': request.build_absolute_uri(reverse('cafes:table-scan', kwargs=params)),
            }
        qr.add_data(payload)
        qr.make(fit=True)

        img = qr.make_image(
            fill_color='black',
            back_color='white'
        )

        buffer = BytesIO()

        img.save(
            buffer,
            format='PNG'
        )

        buffer.seek(0)

        img_base64 = base64.b64encode(
            buffer.getvalue()
        ).decode()

        return Response(
            {
                'table_id': table.id,
                'table_number': table.table_number,
                'qr_code': f'data:image/png;base64,{img_base64}',
                **urls,
            },
            status=status.HTTP_200_OK
        )
