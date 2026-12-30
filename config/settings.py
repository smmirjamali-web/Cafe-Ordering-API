import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ['SECRET_KEY']
DEBUG = os.getenv(
    'DEBUG',
    'False',
).strip().lower() in {'true', '1', 'yes', 'on'}
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv('ALLOWED_HOSTS', '').split(',')
    if host.strip()
]
CAFE_DOMAIN_ROUTING = os.getenv('CAFE_DOMAIN_ROUTING', 'False').lower() == 'true'
CAFE_PLATFORM_HOSTS = {host.strip().lower() for host in os.getenv('CAFE_PLATFORM_HOSTS', '').split(',') if host.strip()}
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
]
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',
    'corsheaders',
    'django_filters',
    'drf_spectacular',

    'cafes',
    'menu',
    'orders',
    'users',
    'discounts',
    'notifications',
    'payments',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'config.health.RequestLogMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'cafes.domains.CafeDomainMiddleware',
]

# Basic Security Settings
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

# Trust the original HTTPS scheme forwarded by the trusted proxy.
if os.getenv('TRUST_PROXY_SSL_HEADER', 'False').lower() == 'true':
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# HTTPS settings are configured through environment variables.
# Enable them only after confirming the production proxy configuration.
SECURE_SSL_REDIRECT = os.getenv(
    'SECURE_SSL_REDIRECT',
    str(not DEBUG),
).strip().lower() in {'true', '1', 'yes', 'on'}

SECURE_HSTS_SECONDS = int(
    os.getenv(
        'SECURE_HSTS_SECONDS',
        '31536000' if not DEBUG else '0',
    )
)

SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv('SECURE_HSTS_INCLUDE_SUBDOMAINS', 'False').lower() == 'true'
SECURE_HSTS_PRELOAD = os.getenv('SECURE_HSTS_PRELOAD', 'False').lower() == 'true'

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# PostgreSQL Database
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ['DB_NAME'],
        'USER': os.environ['DB_USER'],
        'PASSWORD': os.environ['DB_PASSWORD'],
        'HOST': os.environ['DB_HOST'],
        'PORT': os.getenv('DB_PORT', '5432'),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'fa-ir'
TIME_ZONE = 'Asia/Tehran'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'public' / 'static'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'public' / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Custom User Model
AUTH_USER_MODEL = 'users.CustomUser'

# DRF throttling and verification codes share the same production cache.
CACHE_URL = os.getenv('CACHE_URL', '' if DEBUG else 'redis://127.0.0.1:6379/1')
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': CACHE_URL,
        'OPTIONS': {'socket_connect_timeout': 2, 'socket_timeout': 2},
    } if CACHE_URL else {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'cafe-development',
    }
}
SIMPLE_JWT = {'CHECK_REVOKE_TOKEN': True} # nosec B105 - token revocation flag, not a credential

# REST Framework
REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'NUM_PROXIES': int(os.getenv('API_NUM_PROXIES', '0')),
    'DEFAULT_FILTER_BACKENDS': [
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
        'django_filters.rest_framework.DjangoFilterBackend',
    ],
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ],
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
        'rest_framework.throttling.ScopedRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': os.getenv('API_ANON_THROTTLE_RATE', '60/min'),
        'user': os.getenv('API_USER_THROTTLE_RATE', '120/min'),
        'auth_sensitive': os.getenv('API_AUTH_THROTTLE_RATE', '20/min'),
    },
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Shahin Cafe API',
    'DESCRIPTION': 'REST API for Shahin Cafe management system',
    'VERSION': '1.0.0',

    'SERVE_INCLUDE_SCHEMA': False,
    'ENUM_NAME_OVERRIDES': {
        'OrderStatusEnum': 'orders.models.Order.STATUS_CHOICES',
        'TransactionStatusEnum': 'payments.models.PaymentTransaction.STATUS_CHOICES',
    },

    'SWAGGER_UI_SETTINGS': {
        'deepLinking': True,
        'persistAuthorization': False,
        'displayOperationId': False,
        'defaultModelsExpandDepth': -1,
        'defaultModelExpandDepth': 0,
        'docExpansion': 'none',
        'filter': True,
    },
}

# CORS
DEFAULT_CORS_ALLOWED_ORIGINS = (
    'http://localhost:3000,'
    'http://127.0.0.1:3000,'
    'http://localhost:8000,'
    'http://127.0.0.1:8000'
    if DEBUG
    else ''
)

CORS_ALLOWED_ORIGINS = [
    origin.strip().rstrip('/')
    for origin in os.getenv(
        'CORS_ALLOWED_ORIGINS',
        DEFAULT_CORS_ALLOWED_ORIGINS,
    ).split(',')
    if origin.strip()
]

# Celery
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379')
CELERY_RESULT_BACKEND = os.getenv('CELERY_RESULT_BACKEND', 'redis://localhost:6379')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'Asia/Tehran'
CELERY_BEAT_SCHEDULE = {
    'dispatch-order-notifications': {
        'task': 'notifications.tasks.dispatch_order_notifications',
        'schedule': 15.0,
    },
    'retry-payment-verifications': {
        'task': 'payments.tasks.retry_payment_verifications',
        'schedule': 30.0,
    },
}

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'application': {'format': '%(asctime)s %(levelname)s %(name)s %(message)s'}},
    'handlers': {'application': {'class': 'logging.StreamHandler', 'formatter': 'application'}},
    'loggers': {
        name: {'handlers': ['application'], 'level': os.getenv('APP_LOG_LEVEL', 'INFO'), 'propagate': False}
        for name in ('orders', 'payments', 'notifications', 'users', 'config.health')
    },
}

# Email
EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend'
)
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')

# Payment Gateway
ZARINPAL_MERCHANT_ID = os.getenv('ZARINPAL_MERCHANT_ID', '')
ZARINPAL_SANDBOX = os.getenv('ZARINPAL_SANDBOX', 'False').lower() == 'true'
ZARINPAL_SANDBOX_MERCHANT_ID = os.getenv('ZARINPAL_SANDBOX_MERCHANT_ID', '')
ZARINPAL_API_URL = (
    'https://sandbox.zarinpal.com/pg/v4' if ZARINPAL_SANDBOX else 'https://api.zarinpal.com/pg/v4'
)
SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID = os.getenv('SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID', '').strip()
SUBSCRIPTION_ZARINPAL_CALLBACK_ORIGIN = os.getenv('SUBSCRIPTION_ZARINPAL_CALLBACK_ORIGIN', '').strip()

# SMS Service
KAVEH_NEGAR_API_KEY = os.getenv('KAVEH_NEGAR_API_KEY', '')
KAVEH_NEGAR_SENDER = os.getenv('KAVEH_NEGAR_SENDER', '')
