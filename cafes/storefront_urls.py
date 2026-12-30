from django.urls import path

from .storefront import storefront

app_name = "storefront"

urlpatterns = [
    path("", storefront, name="domain"),
    path("c/<slug:cafe_slug>/", storefront, name="menu"),
    path("c/<slug:cafe_slug>/t/<slug:token>/", storefront, name="table"),
]
