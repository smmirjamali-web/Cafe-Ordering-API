from django.contrib.auth.views import LogoutView
from django.urls import path, reverse_lazy

from .panel_views import CafePanelLoginView, cafe_panel_index, cafe_subscription_panel

app_name = "cafe_panel"

urlpatterns = [
    path("", cafe_panel_index, name="index"),
    path("login/", CafePanelLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(next_page=reverse_lazy("cafe_panel:login")), name="logout"),
    path("cafes/<slug:cafe_slug>/subscription/", cafe_subscription_panel, name="subscription"),
]
