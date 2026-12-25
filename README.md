# Cafe Ordering API

A REST API backend for a café ordering system, built with Django and Django REST Framework.
It handles the menu, table QR codes, guest and registered orders, discount codes, online payment through Zarinpal, and SMS order notifications.

This is a backend-only project (no frontend). The interface language is Persian (`fa-ir`), the timezone is `Asia/Tehran`, and prices are in Toman.

## Features

- **Menu**: categories and menu items with filtering and search; staff manage content, everyone can read it
- **Tables and QR codes**: each table can generate a QR code image
- **Orders**: guests can order with just a name and phone number; registered users get their own order history
  - Delivery methods: `pickup` or `delivery`
  - Status flow: `pending → confirmed → preparing → ready → served` (or `cancelled`)
  - Payment status: `unpaid`, `paid`, `refunded`
- **Discount codes**: percentage or fixed amount, with validity dates and usage tracking
- **Payments**: Zarinpal gateway integration with payment initiation, callback verification, protection against duplicate pending payments, and an audited admin action for resolving unreferenced payment reservations
- **Notifications**: order SMS through Kavenegar, persisted in a PostgreSQL outbox before Celery delivery
- **Authentication**: JWT (SimpleJWT), Django sessions, and SMS verification for registering or changing a phone number
- **API documentation**: Swagger UI generated with drf-spectacular
- **Security**: API rate limiting, HTTPS and HSTS settings for production, secrets loaded from environment variables

## Tech Stack

- Python 3.14
- Django 6.1, Django REST Framework
- PostgreSQL
- Celery and Redis
- SimpleJWT, drf-spectacular, django-filter, django-cors-headers
- qrcode and Pillow (table QR codes)
- Kavenegar (SMS) and Zarinpal (payments)

## Project Structure

```
Cafe-Ordering-API/
├── config/           # Settings, URL routing, Celery app
├── menu/             # Categories, menu items, tables, QR codes
├── orders/           # Orders, order items, payment records
├── users/            # Custom user model, guest customers, permissions
├── discounts/        # Discount codes and usage tracking
├── payments/         # Zarinpal gateway, payment initiation and verification
├── notifications/    # Notification model, SMS service, Celery tasks
├── .github/workflows/security.yml   # CI pipeline
└── manage.py
```

## Getting Started

### 1. Clone and create a virtual environment

```bash
git clone https://github.com/smmirjamali-web/Cafe-Ordering-API.git
cd Cafe-Ordering-API
python -m venv venv
source venv/bin/activate      # Linux / macOS
venv\Scripts\activate         # Windows
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Create a `.env` file in the project root. Never commit this file (it is already in `.gitignore`).

```env
# Django
SECRET_KEY=change-me
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# Database (PostgreSQL)
DB_NAME=cafe_ordering
DB_USER=postgres
DB_PASSWORD=your-db-password
DB_HOST=localhost
DB_PORT=5432

# Celery and Redis
CELERY_BROKER_URL=redis://localhost:6379
CELERY_RESULT_BACKEND=redis://localhost:6379
CACHE_URL=redis://localhost:6379/1

# Payment (Zarinpal)
ZARINPAL_MERCHANT_ID=your-merchant-id

# SMS (Kavenegar)
KAVEH_NEGAR_API_KEY=your-api-key
KAVEH_NEGAR_SENDER=your-sender-number

# Email (optional)
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
```

`SECRET_KEY` and the `DB_*` variables are required; the app will not start without them.

Optional settings: `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`, `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `API_ANON_THROTTLE_RATE`, `API_USER_THROTTLE_RATE`, `EMAIL_BACKEND`.

### 4. Set up the database and run the server

Make sure PostgreSQL is running and the database exists, then:

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### 5. Start Celery worker and Beat

Make sure Redis is running, then start the worker and a single Beat process in separate terminals:

```bash
celery -A config worker -l info
celery -A config beat -l info
```

The API is available at `http://127.0.0.1:8000/`.

## API Overview

Interactive documentation: **`/swagger/`** (OpenAPI schema at `/api/schema/`).

| Area | Base path | Notes |
|---|---|---|
| Auth | `/api/token/`, `/api/token/refresh/` | Obtain and refresh JWT tokens |
| Menu | `/api/menu/categories/`, `/api/menu/items/`, `/api/menu/tables/` | Public menu read, admin writes and table management. `tables/<id>/generate_qr/` returns a QR code |
| Orders | `/api/orders/orders/` | Anyone can create an order; users see their own orders. Extra actions: `my_orders`, `table_orders` (admin), `update_status` (admin), `apply_discount` |
| Order payments | `/api/orders/payments/` | Read-only payment records |
| Users | `/api/users/registered/`, `/api/users/guests/` | Includes `me`, `request_phone_verification`, `change_phone`, `change_password`, and guest `create_or_get` |
| Discounts | `/api/discounts/codes/`, `/api/discounts/usage/` | `validate_code` to check a code; the rest is admin only |
| Payments | `/api/payments/gateways/`, `/api/payments/transactions/` | `transactions/initiate/` starts a payment, `transactions/callback/` receives the gateway response |
| Notifications | `/api/notifications/notifications/`, `/api/notifications/templates/` | Authenticated or admin access |

### Creating an order

```json
POST /api/orders/orders/
{
    "guest_phone": "09123456789",
    "guest_name": "علی رضایی",
    "delivery_method": "delivery",
    "delivery_address": "تهران، خیابان آزادی",
    "items": [
        { "menu_item_id": 1, "quantity": 2 },
        { "menu_item_id": 3, "quantity": 1, "notes": "بدون شکر" }
    ],
    "notes": ""
}
```

Logged-in users send the same body without the `guest_*` fields. An order accepts up to 100 lines and 100 units per line. Order-history and table-order actions use the standard paginated response envelope.

### Testing payments with the official Zarinpal sandbox

Use a separate local database for test transactions. Set `ZARINPAL_SANDBOX=True` and set `ZARINPAL_SANDBOX_MERCHANT_ID` to a test UUID. Configure the sandbox gateway's `callback_url` to the local payment callback. Request, checkout, and verification use the official sandbox host in this mode.

### Registering and changing account credentials

- Post `phone_number` to `/api/users/registered/request_phone_verification/`. For registration, call this endpoint while signed out. Submit `phone_number`, `verification_code`, and `password` to `/api/users/registered/` after receiving the SMS.
- To change a phone number, request verification while signed in, then send the new number and code to `/api/users/registered/change_phone/`.
- Post `current_password` and `new_password` to `/api/users/registered/change_password/`. A password change invalidates tokens issued with the previous password.
- `check_phone` acknowledges well-formed requests without revealing account existence. Guest `create_or_get` acknowledges a valid request with the same response for new and existing records.

## Authentication and Permissions

- The default permission is `IsAuthenticatedOrReadOnly`. Each viewset tightens or relaxes it per action.
- Normal users can only access their own orders and payments (`IsOrderOwnerOrStaff`); staff can access everything.
- Creating an order and reading the menu do not require login.
- Writing menu data, changing order status, and managing discounts require an admin user.

## Admin Panel

Available at `/admin/` for managing menu items, orders, users, discount codes, notifications, and payment transactions.

## Tests

```bash
python manage.py test
```

The suite covers payment verification and receipts, discount concurrency, order rollback and admin entry points, phone verification and password changes, notification retries, and menu query counts. Run against PostgreSQL to exercise row locks.

## Continuous Integration

A GitHub Actions workflow (`.github/workflows/security.yml`) runs on every push to `main` and every pull request:

1. Start a PostgreSQL service
2. Run Ruff, then run the Django tests and publish branch coverage
3. Check migration consistency and run `manage.py check` and `check --deploy`
4. Audit dependencies with `pip-audit`
5. Scan the code with Bandit

## Production Notes

- When `DEBUG=False`, HTTPS redirection is enabled and HSTS defaults to one year. Set `SECURE_SSL_REDIRECT=False` only for a deliberate exception.
- When the reverse proxy terminates TLS and overwrites `X-Forwarded-Proto`, set `TRUST_PROXY_SSL_HEADER=True`. Enable `SECURE_HSTS_INCLUDE_SUBDOMAINS` and `SECURE_HSTS_PRELOAD` only where the domain and its subdomains meet those requirements.
- Set `CACHE_URL` to a Redis instance shared by all API workers. If requests come through trusted proxies, configure `API_NUM_PROXIES` to match their count and have the edge sanitize `X-Forwarded-For`. Set the Kavenegar credentials and run Celery worker and Beat before enabling phone verification. Review notification events marked failed or uncertain in Django admin. An uncertain SMS delivery requires reconciliation before resending.
- Static files are collected into `public/static` and media files are stored in `public/media`.
- Set `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` for your frontend domain.
- API throttling defaults to 60 requests per minute for anonymous users and 120 for authenticated users. Adjust with `API_ANON_THROTTLE_RATE` and `API_USER_THROTTLE_RATE`.
- The migrations disable stored passwords with unrecognized hashes, rebuild missing receipts for historically successful paid orders, restore recorded discounts, and remove the unused gateway `api_key` column. Affected accounts require a password reset. Existing JWTs issued before the credential-revocation setting was enabled require signing in again. Configure `ZARINPAL_MERCHANT_ID` through the deployment secret store.

## Roadmap

- Add a Dockerfile and `docker-compose.yml`
- Split development-only packages (mypy, type stubs) out of `requirements.txt`
