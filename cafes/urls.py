from django.urls import include, path
from rest_framework.routers import SimpleRouter

from discounts.views import CafeDiscountCodeViewSet, DiscountCodeUsageViewSet
from menu.views import CategoryViewSet, MenuItemViewSet, TableViewSet
from notifications.views import CafeNotificationTemplateViewSet, NotificationViewSet

from .membership_views import StaffMembershipViewSet
from .subscription_views import (
    SubscriptionCallbackView,
    SubscriptionCheckoutsView,
    SubscriptionStatusView,
    SubscriptionVerifyView,
)
from .views import CafeBrandView

app_name = "cafes"
router = SimpleRouter()
router.register("categories", CategoryViewSet, basename="category")
router.register("items", MenuItemViewSet, basename="menu-item")
router.register("tables", TableViewSet, basename="table")

discounts = SimpleRouter()
discounts.register("codes", CafeDiscountCodeViewSet, basename="discount-code")
discounts.register("usage", DiscountCodeUsageViewSet, basename="discount-usage")

notifications = SimpleRouter()
notifications.register("notifications", NotificationViewSet, basename="notification")
notifications.register("templates", CafeNotificationTemplateViewSet, basename="template")

members = SimpleRouter()
members.register("members", StaffMembershipViewSet, basename="member")

urlpatterns = [
    path("<slug:cafe_slug>/", CafeBrandView.as_view(), name="branding"),
    path("<slug:cafe_slug>/", include(members.urls)),
    path("<slug:cafe_slug>/subscription/", SubscriptionStatusView.as_view(), name="subscription"),
    path("<slug:cafe_slug>/subscription/checkouts/", SubscriptionCheckoutsView.as_view(), name="subscription-checkouts"),
    path("<slug:cafe_slug>/subscription/checkouts/<uuid:checkout_id>/verify/", SubscriptionVerifyView.as_view(),
         name="subscription-verify"),
    path("<slug:cafe_slug>/subscription/callback/", SubscriptionCallbackView.as_view(), name="subscription-callback"),
    path("<slug:cafe_slug>/menu/", include(router.urls)),
    path("<slug:cafe_slug>/orders/", include(("orders.urls", "orders"))),
    path("<slug:cafe_slug>/discounts/", include((discounts.urls, "discounts"))),
    path("<slug:cafe_slug>/payments/", include(("payments.urls", "payments"))),
    path("<slug:cafe_slug>/notifications/", include((notifications.urls, "notifications"))),
]
