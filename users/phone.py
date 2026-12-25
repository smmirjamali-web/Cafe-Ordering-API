import re
import secrets
import unicodedata

from django.conf import settings
from django.core.cache import cache
from django.utils.crypto import constant_time_compare, salted_hmac
from kombu.exceptions import OperationalError
from rest_framework import serializers
from rest_framework.exceptions import APIException, Throttled

PHONE_PATTERN = re.compile(r"09[0-9]{9}\Z")
CODE_PATTERN = re.compile(r"[0-9]{6}\Z")
CHALLENGE_TTL = 300


class VerificationUnavailable(APIException):
    status_code = 503
    default_detail = "ارسال کد تأیید موقتاً در دسترس نیست."


def normalize_phone(value):
    value = "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in value)
    value = re.sub(r"[\s-]+", "", value)
    if value.startswith("+98"):
        value = "0" + value[3:]
    elif value.startswith("0098"):
        value = "0" + value[4:]
    if not PHONE_PATTERN.fullmatch(value):
        raise serializers.ValidationError("شمارهٔ تلفن همراه معتبر نیست.")
    return value


class PhoneField(serializers.CharField):
    def __init__(self, **kwargs):
        super().__init__(max_length=32, **kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        return normalize_phone(value) if value else value


def send_phone_challenge(phone, owner="registration"):
    from notifications.tasks import deliver_phone_challenge

    if not settings.KAVEH_NEGAR_API_KEY or not settings.KAVEH_NEGAR_SENDER:
        raise VerificationUnavailable()
    if not cache.add(f"phone-cooldown:{phone}", True, timeout=60):
        raise Throttled(wait=60)
    key = f"phone-challenge:{owner}:{phone}"
    code = f"{secrets.randbelow(1_000_000):06d}"
    nonce = secrets.token_hex(16)
    digest = salted_hmac("phone-verification", f"{key}:{nonce}:{code}").hexdigest()
    cache.set(key, (nonce, digest), timeout=CHALLENGE_TTL)
    cache.set(f"{key}:{nonce}:attempts", 0, timeout=CHALLENGE_TTL)
    try:
        deliver_phone_challenge.apply_async(
            args=(phone, code), argsrepr="(<redacted>, <redacted>)", expires=CHALLENGE_TTL
        )
    except (OSError, OperationalError, RuntimeError) as exc:
        cache.delete(key)
        cache.delete(f"phone-cooldown:{phone}")
        raise VerificationUnavailable() from exc


def verify_phone_challenge(phone, code, owner="registration"):
    key = f"phone-challenge:{owner}:{phone}"
    challenge = cache.get(key)
    invalid = serializers.ValidationError({"verification_code": "کد تأیید نامعتبر یا منقضی است."})
    if not challenge or not CODE_PATTERN.fullmatch(code):
        raise invalid
    nonce, digest = challenge
    try:
        attempts = cache.incr(f"{key}:{nonce}:attempts")
    except ValueError as exc:
        raise invalid from exc
    if attempts > 5:
        raise Throttled(wait=CHALLENGE_TTL)
    expected = salted_hmac("phone-verification", f"{key}:{nonce}:{code}").hexdigest()
    if not constant_time_compare(digest, expected):
        raise invalid
    if not cache.add(f"{key}:{nonce}:used", True, timeout=CHALLENGE_TTL):
        raise invalid
