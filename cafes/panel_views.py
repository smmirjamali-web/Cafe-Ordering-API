from math import ceil

from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import ValidationError as APIValidationError
from rest_framework.throttling import ScopedRateThrottle

from users.phone import normalize_phone

from .access import subscription_cafes_for


class CafePanelLoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "شماره موبایل یا رمز عبور درست نیست، یا دسترسی مالک کافه را ندارید.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        phone = self.fields["username"]
        phone.label = "شماره موبایل"
        phone.max_length = 32
        phone.widget.attrs.update({"inputmode": "tel", "autocomplete": "username", "dir": "ltr",
                                   "placeholder": "۰۹۱۲۱۲۳۴۵۶۷", "maxlength": 32})
        self.fields["password"].label = "رمز عبور"

    def clean(self):
        if self.cleaned_data.get("username"):
            try:
                self.cleaned_data["username"] = normalize_phone(self.cleaned_data["username"])
            except APIValidationError as exc:
                raise self.get_invalid_login_error() from exc
        return super().clean()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser and not subscription_cafes_for(user).exists():
            raise ValidationError(self.error_messages["invalid_login"], code="invalid_login")


class CafePanelLoginView(LoginView):
    template_name = "cafes/panel/login.html"
    authentication_form = CafePanelLoginForm
    next_page = reverse_lazy("cafe_panel:index")
    throttle_scope = "auth_sensitive"

    def post(self, request, *args, **kwargs):
        throttle = ScopedRateThrottle()
        if throttle.allow_request(request, self):
            return super().post(request, *args, **kwargs)
        form = self.get_form_class()(request)
        response = self.render_to_response(self.get_context_data(form=form, throttled=True), status=429)
        wait = throttle.wait()
        if wait is not None:
            response["Retry-After"] = ceil(wait)
        return response


@never_cache
@login_required(login_url="cafe_panel:login")
def cafe_panel_index(request):
    cafes = subscription_cafes_for(request.user)
    first = list(cafes[:2])
    if len(first) == 1:
        return redirect("cafe_panel:subscription", cafe_slug=first[0].slug)
    return render(request, "cafes/panel/index.html", {"cafes": cafes})


@never_cache
@login_required(login_url="cafe_panel:login")
def cafe_subscription_panel(request, cafe_slug):
    cafes = subscription_cafes_for(request.user)
    cafe = get_object_or_404(cafes, slug=cafe_slug)
    return render(request, "cafes/panel/subscription.html", {
        "cafe": cafe, "has_other_cafes": cafes.exclude(pk=cafe.pk).exists(),
    })
