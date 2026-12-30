"""درگاه پرداخت زرین‌پال."""

from threading import local

import requests
from django.conf import settings

_http = local()


def gateway_session():
    if not hasattr(_http, 'session'):
        _http.session = requests.Session()
    return _http.session


class ZarinpalGateway:
    @staticmethod
    def configured_merchant_id(fallback=''):
        if settings.ZARINPAL_SANDBOX:
            return settings.ZARINPAL_SANDBOX_MERCHANT_ID
        return settings.ZARINPAL_MERCHANT_ID or fallback

    @staticmethod
    def payment_url(authority, *, sandbox=None):
        sandbox = settings.ZARINPAL_SANDBOX if sandbox is None else sandbox
        host = 'sandbox.zarinpal.com' if sandbox else 'www.zarinpal.com'
        return f'https://{host}/pg/StartPay/{authority}'

    def __init__(self, merchant_id=None, api_url=None, *, sandbox=None):
        self.merchant_id = self.configured_merchant_id() if merchant_id is None else merchant_id
        self.sandbox = settings.ZARINPAL_SANDBOX if sandbox is None else sandbox
        if api_url is None:
            if self.sandbox == settings.ZARINPAL_SANDBOX:
                api_url = settings.ZARINPAL_API_URL
            else:
                host = 'sandbox.zarinpal.com' if self.sandbox else 'api.zarinpal.com'
                api_url = f'https://{host}/pg/v4'
        self.api_url = api_url.rstrip('/')

        self.request_url = (
            f'{self.api_url}/payment/request.json'
        )

        self.verify_url = (
            f'{self.api_url}/payment/verify.json'
        )

    def request_payment(
        self,
        amount,
        order_id,
        customer_email,
        customer_phone,
        callback_url,
        *,
        description=None,
    ):
        """درخواست پرداخت از زرین‌پال."""

        if not self.merchant_id:
            return {
                'success': False,
                'error': 'شناسه پذیرنده درگاه تنظیم نشده است.',
            }

        if int(amount) <= 0:
            return {
                'success': False,
                'error': 'مبلغ پرداخت معتبر نیست.',
            }

        data = {
            'merchant_id': self.merchant_id,
            'amount': int(amount),
            'currency': 'IRT',
            'description': description or (
                f'سفارش #{order_id} - کافه شاهین'
            ),
            'email': customer_email,
            'mobile': customer_phone,
            'callback_url': callback_url,
            'metadata': {
                'mobile': customer_phone,
                'email': customer_email,
            },
        }

        try:
            response = gateway_session().post(
                self.request_url,
                json=data,
                timeout=(3, 10),
            )

            result = response.json()
        except requests.RequestException:
            return {
                'success': False,
                'retryable': True,
                'error': (
                    'ارتباط با درگاه پرداخت برقرار نشد؛ '
                    'نتیجه درخواست نامشخص است.'
                ),
            }

        except ValueError:
            return {
                'success': False,
                'retryable': True,
                'error': (
                    'پاسخ دریافتی از درگاه معتبر نیست؛ '
                    'نتیجه درخواست نامشخص است.'
                ),
            }

        if not response.ok:
            return {
                'success': False,
                'retryable': (
                        response.status_code == 429
                        or response.status_code >= 500
                ),
                'error': 'درگاه پرداخت درخواست را نپذیرفت.',
            }

        gateway_data = result.get('data') if isinstance(result, dict) else None
        if not isinstance(gateway_data, dict):
            return {
                'success': False,
                'retryable': not (isinstance(result, dict) and isinstance(result.get('errors'), dict)),
                'error': 'ساختار پاسخ درگاه معتبر نیست.',
            }

        if (
            gateway_data.get('code') == 100
            and gateway_data.get('authority')
        ):
            authority = gateway_data['authority']

            return {
                'success': True,
                'authority': authority,
                'payment_url': self.payment_url(authority, sandbox=self.sandbox),
            }

        return {
            'success': False,
            'error': 'درگاه پرداخت نتوانست درخواست را ثبت کند.',
        }

    def verify_payment(self, authority, amount):
        """استعلام و تأیید پرداخت از درگاه."""

        if not self.merchant_id:
            return {
                'success': False,
                'retryable': False,
                'error': 'شناسه پذیرنده درگاه تنظیم نشده است.',
            }

        if not authority or int(amount) <= 0:
            return {
                'success': False,
                'retryable': False,
                'error': 'شناسه یا مبلغ پرداخت معتبر نیست.',
            }

        data = {
            'merchant_id': self.merchant_id,
            'authority': authority,
            'amount': int(amount),
        }

        try:
            response = gateway_session().post(
                self.verify_url,
                json=data,
                timeout=(3, 10),
            )
        except requests.RequestException:
            return {
                'success': False,
                'retryable': True,
                'error': 'ارتباط با درگاه برای تأیید پرداخت برقرار نشد.',
            }

        try:
            result = response.json()
        except ValueError:
            return {
                'success': False,
                'retryable': True,
                'error': 'پاسخ تأیید درگاه معتبر نیست.',
            }

        if not response.ok:
            is_retryable = (
                    response.status_code == 429
                    or response.status_code >= 500
            )

            return {
                'success': False,
                'retryable': is_retryable,
                'error': 'درگاه پرداخت را تأیید نکرد.',
            }

        if not isinstance(result, dict):
            return {
                'success': False,
                'retryable': True,
                'error': 'ساختار پاسخ درگاه معتبر نیست.',
            }

        gateway_data = result.get('data')

        if not isinstance(gateway_data, dict):
            # خطای ساختاریافته درگاه معمولاً نشان‌دهنده
            # رد درخواست است، نه صرفاً قطع ارتباط.
            if isinstance(result.get('errors'), dict):
                return {
                    'success': False,
                    'retryable': False,
                    'error': 'درگاه درخواست تأیید را نپذیرفت.',
                }

            return {
                'success': False,
                'retryable': True,
                'error': 'اطلاعات تأیید دریافتی از درگاه معتبر نیست.',
            }

        gateway_code = gateway_data.get('code')

        if gateway_code in [100, 101]:
            ref_id = gateway_data.get('ref_id')

            if not ref_id:
                return {
                    'success': False,
                    'retryable': True,
                    'error': 'کد رهگیری در پاسخ تأیید درگاه وجود ندارد.',
                }

            return {
                'success': True,
                'retryable': False,
                'ref_id': ref_id,
                'card_hash': gateway_data.get('card_hash', ''),
            }

        return {
            'success': False,
            'retryable': False,
            'error': 'تأیید پرداخت توسط درگاه ناموفق بود.',
        }
