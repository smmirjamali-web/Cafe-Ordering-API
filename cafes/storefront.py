from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from menu.models import Category, MenuItem, Table

from .entitlements import effective_entitlements
from .models import Cafe


@require_safe
def storefront(request, cafe_slug=None, token=None):
    cafes = Cafe.objects.published()
    if cafe_slug is None:
        domain = getattr(request, "cafe_domain", None)
        if domain is None:
            raise Http404()
        cafe = get_object_or_404(cafes, pk=domain.cafe_id)
    else:
        cafe = get_object_or_404(cafes, slug=cafe_slug)
    table = get_object_or_404(Table, cafe=cafe, qr_code=token, is_active=True) if token else None
    categories = Category.objects.filter(cafe=cafe, is_active=True)
    items = MenuItem.objects.filter(
        category__cafe=cafe, category__is_active=True, is_active=True, is_available=True,
    ).select_related("category").order_by("category__order", "name", "pk")
    selected = request.GET.get("category", "")
    if selected:
        items = items.filter(category=get_object_or_404(categories, slug=selected))
    return render(request, "cafes/storefront.html", {
        "cafe": cafe, "table": table, "categories": categories, "selected": selected,
        "menu": Paginator(items, 24).get_page(request.GET.get("page", 1)),
        "allows_ordering": effective_entitlements(cafe.pk)["allows_ordering"],
    })
