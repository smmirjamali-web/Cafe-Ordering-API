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
- **Notifications**: order SMS messages through Kavenegar, sent in the background with Celery and Redis
- **Authentication**: JWT (SimpleJWT) plus session authentication, with custom permissions so users can only see their own orders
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

### 5. Start the Celery worker (for SMS notifications)

Make sure Redis is running, then in a second terminal:

```bash
celery -A config worker -l info
```

The API is available at `http://127.0.0.1:8000/`.

## API Overview

Interactive documentation: **`/swagger/`** (OpenAPI schema at `/api/schema/`).

| Area | Base path | Notes |
|---|---|---|
| Auth | `/api/token/`, `/api/token/refresh/` | Obtain and refresh JWT tokens |
| Menu | `/api/menu/categories/`, `/api/menu/items/`, `/api/menu/tables/` | Public read, admin write. `tables/<id>/generate_qr/` returns a QR code |
| Orders | `/api/orders/orders/` | Anyone can create an order; users see their own orders. Extra actions: `my_orders`, `table_orders` (admin), `update_status` (admin), `apply_discount` |
| Order payments | `/api/orders/payments/` | Read-only payment records |
| Users | `/api/users/registered/`, `/api/users/guests/` | Includes `me`, `check_phone`, `create_or_get` |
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

Logged-in users send the same body without the `guest_*` fields; the order is linked to their account.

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

The test suite has about 48 tests covering payments (initiation, verification, duplicate handling, reservation resolution), discounts, orders, and production security settings. The `menu` and `notifications` apps do not have tests yet.

## Continuous Integration

A GitHub Actions workflow (`.github/workflows/security.yml`) runs on every push to `main` and every pull request:

1. Start a PostgreSQL service
2. Run the Django tests
3. Run `manage.py check`, including `check --deploy` with production settings
4. Audit dependencies with `pip-audit`
5. Scan the code with Bandit

## Production Notes

- When `DEBUG=False`, HTTPS redirection is enabled and HSTS defaults to one year. Set `SECURE_SSL_REDIRECT=False` only for a deliberate exception.
- Configure your reverse proxy to terminate TLS and overwrite the `X-Forwarded-Proto` header. Do not trust it from arbitrary clients.
- Enable HSTS only after HTTPS works reliably for every hostname.
- Static files are collected into `public/static` and media files are stored in `public/media`.
- Set `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` for your frontend domain.
- API throttling defaults to 60 requests per minute for anonymous users and 120 for authenticated users. Adjust with `API_ANON_THROTTLE_RATE` and `API_USER_THROTTLE_RATE`.
- A passing CI workflow does not replace staging checks for TLS, secrets, backups, and rollback procedures on your hosting platform.

## Roadmap

- Add tests for the `menu` and `notifications` apps
- Add a Dockerfile and `docker-compose.yml`
- Split development-only packages (mypy, type stubs) out of `requirements.txt`
