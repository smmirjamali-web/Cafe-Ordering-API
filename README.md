# Cafe Ordering API

A REST API backend for a café ordering system, built with Django and Django REST Framework.
It handles the menu, table QR codes, guest and registered orders, discount codes, online payment through Zarinpal, and SMS order notifications.

The project includes a shared Persian storefront and café management panel. The timezone is `Asia/Tehran`, and prices are in Toman.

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

Install a C compiler and the Python, JPEG, and zlib development headers for your platform. The pinned Pillow dependency is built from source.

```bash
python -m pip install -r requirements.txt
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
CELERY_BROKER_URL=redis://127.0.0.1:6379/1
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/2
CACHE_URL=redis://127.0.0.1:6379/0

# Payment (Zarinpal)
ZARINPAL_MERCHANT_ID=your-merchant-id

# SMS (Kavenegar, optional for local order and payment testing)
KAVEH_NEGAR_API_KEY=
KAVEH_NEGAR_SENDER=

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

Start Redis and check that `redis-cli ping` returns `PONG`. Run each Celery command in its own terminal with the virtual environment active.

```bash
python -m celery -A config worker -l info
python -m celery -A config beat -l info
```

Run `python -m celery -A config inspect ping` to check that the worker replies. Beat schedules order notifications and retries for payment verification. Check the worker logs to confirm it receives and runs those tasks.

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

### Multi-café storefronts

One Django deployment and PostgreSQL schema serve all cafés. The shared storefront at `/c/<cafe_slug>/` uses the café's name, logo, three hex colors, font preset, and contact details. Menu items inherit their café from their category, and each café can use the same category slug as another café. A table QR opens this storefront with the table selected.

| Endpoint | Access |
|---|---|
| `GET /api/cafes/<cafe_slug>/` | Public branding for a published café |
| `PATCH /api/cafes/<cafe_slug>/` | A café owner or manager can update its branding |
| `/api/cafes/<cafe_slug>/menu/categories/` | Public reads of active categories; member-only management |
| `/api/cafes/<cafe_slug>/menu/items/` | Public reads of available items; member-only management |
| `/api/cafes/<cafe_slug>/menu/tables/` | Owners and managers manage tables. Employees can view tables and obtain QR codes. |
| `/api/cafes/<cafe_slug>/orders/orders/` | Customers can create orders and signed-in customers can read their own orders; café managers manage the café's orders |
| `/api/cafes/<cafe_slug>/discounts/codes/` | Café managers create and update discounts; customers can use `validate_code/` and apply valid codes to their orders |
| `/api/cafes/<cafe_slug>/payments/transactions/` | Start and check payments for orders belonging to the café |
| `/api/cafes/<cafe_slug>/orders/payments/` | Customers can read their receipts; café managers can read their café's receipts |
| `/api/cafes/<cafe_slug>/members/` | Owners manage employee and manager memberships for existing accounts |
| `/api/cafes/<cafe_slug>/notifications/templates/` | Owners and managers manage the café's own notification templates |

The platform superuser provisions cafés and assigns owners in Django admin. Owners manage subscriptions, memberships, and café settings. Managers manage the catalog, discounts, and café operations. Employees can view tables and update order progress. Customers use a shared login and only see their own orders at the selected café. For manually managed cafés, set a future subscription expiry to publish the storefront. An expired or suspended storefront returns HTTP `404`.

The migrations attach the existing data to `shahin` and preserve image paths, QR values, order relations, and payment references. Legacy routes continue to serve that café. For new cafés, table numbers, discount codes, and guest records are scoped to the café. Each generated QR code resolves to an active table within its café.

The platform administrator creates an active Zarinpal gateway for each café in Django admin. In sandbox mode, set that café's `sandbox_merchant_id` and its HTTPS callback URL ending in `/api/cafes/<cafe_slug>/payments/transactions/callback/`. The initial café also supports the legacy environment variables and callback. Verification of a pending transaction uses the merchant and gateway mode recorded when payment started. Callback verification is scoped to the café and can settle an existing transaction after its subscription expires.

### Owner-managed subscriptions

Open `/manage/` and sign in with the café owner's phone number and password. The subscription page shows the current plan, expiry, upcoming terms, and checkout history. The Pay button opens the Zarinpal sandbox and the gateway returns the browser to the same café's panel. Use **Review payment status** to recheck a pending payment. Serve the collected `cafes/panel/` static assets alongside the other Django assets.

Create active subscription plans with their prices in Toman and their durations in days under **Subscription plans** in Django admin. Configure the platform's sandbox merchant and HTTPS callback origin separately from the gateways used for customer orders.

Plans can set limits for new menu items, tables, and staff memberships, and can control order creation and online payments. The purchase records these settings with its price and duration. When a later plan has a smaller limit, records remain available and new additions are restricted until the count drops below that limit.

```env
SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID=00000000-0000-4000-8000-000000000001
SUBSCRIPTION_ZARINPAL_CALLBACK_ORIGIN=https://127.0.0.1:58443
```

The owner can access these endpoints even after the café's subscription expires. Use the cafe slug in each route and authenticate with the owner's account.

| Endpoint | Purpose |
|---|---|
| `GET /api/cafes/<cafe_slug>/subscription/` | Current plan, expiry, scheduled plans, and available plans |
| `GET /api/cafes/<cafe_slug>/subscription/checkouts/` | Checkout history and pending payment links |
| `POST /api/cafes/<cafe_slug>/subscription/checkouts/` | Choose a plan such as `{"plan": "basic"}` and open the returned sandbox payment link |
| `POST /api/cafes/<cafe_slug>/subscription/checkouts/<checkout_id>/verify/` | Recheck a payment after an interrupted return from the gateway |

Select the current plan to renew it, or another plan to schedule a change. After verification, the purchased period starts at the later of the current expiry or the confirmation time. The server uses the price and duration recorded at checkout. Repeated callbacks return the same reference and period. The platform's subscription callback is generated at `/api/cafes/<cafe_slug>/subscription/callback/`, and subscription payments run in the official Zarinpal sandbox.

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

Use a separate local PostgreSQL database for sandbox orders and receipts. Add the following settings and restart Django, the Celery worker, and Beat.

```env
ZARINPAL_SANDBOX=True
ZARINPAL_SANDBOX_MERCHANT_ID=00000000-0000-4000-8000-000000000001
KAVEH_NEGAR_API_KEY=
KAVEH_NEGAR_SENDER=
```

In Django admin, create an active `zarinpal` payment gateway with the test UUID and set its callback URL to `http://127.0.0.1:8000/api/payments/transactions/callback/`. Use the port on which Django is running. Payment initiation, checkout, and verification use `sandbox.zarinpal.com` in sandbox mode.

1. Use an existing local test account and obtain a JWT from `POST /api/token/`. Create an order with an available menu item via `POST /api/orders/orders/`. Use the token for order, payment initiation, and receipt requests. This test can run with Kavenegar disabled.
2. Start payment with `POST /api/payments/transactions/initiate/`. Send the order ID and gateway name, for example `{"order_id": 1, "gateway": "zarinpal"}`. Open the returned `payment_url` and choose **Cancel**. The sandbox returns `Status=NOK`. The transaction becomes `failed`, the order stays `unpaid`, and no receipt is created.
3. Start a new payment for the same order. To test a rejected verification separately, leave the checkout unpaid and call the local callback with the new `Authority` and `Status=OK`. Django verifies the payment with the official sandbox and returns HTTP `400` when verification is rejected. The order stays `unpaid` and has no receipt.
4. Start payment again for the same order and choose **Pay**. The sandbox returns `Status=OK`. After verification, the order becomes `paid` and the authenticated account can read the single receipt at `/api/orders/payments/`. Check that its amount matches the order total.
5. Replay the successful callback. The API returns the same reference ID with `already_verified=true` and the receipt count stays at one. Replaying a failed attempt's callback leaves the successful payment intact. Starting another payment for the paid order returns HTTP `409`.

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

A GitHub Actions workflow (`.github/workflows/security.yml`) runs on pushes to `main` or `master` and on pull requests. The checkout, Python setup, and coverage upload actions use Node.js 24.

1. Start a PostgreSQL service
2. Run Ruff, then run the Django tests and publish branch coverage
3. Check migration consistency and run `manage.py check` and `check --deploy`
4. Audit dependencies with `pip-audit`
5. Scan the code with Bandit

## Local Staging

This setup runs Django with `DEBUG=False` behind Gunicorn and Nginx. Use dedicated PostgreSQL and Redis instances for staging and bind the services to loopback. The example uses PostgreSQL on `55440`, Redis on `56400`, Gunicorn on `58082`, and Nginx on `58080` (HTTP) and `58443` (HTTPS).

### Configure and start the services

1. Start PostgreSQL and create a database named `cafe_staging` owned by a dedicated login role, `cafe_stage`. Start Redis and confirm `redis-cli -p 56400 ping` returns `PONG`.
2. Install the project dependencies in a virtual environment as described in [Getting Started](#getting-started). Install Gunicorn in that environment with `python -m pip install gunicorn==27.0.1` and install Nginx through your system package manager.
3. Create a private `.env.staging` from the example below. Set a generated Django secret (for example, with `openssl rand -hex 48`) and the password for the staging database role.

```env
PYTHON_DOTENV_DISABLED=1
SECRET_KEY='replace-with-a-generated-staging-secret'
DEBUG=False
ALLOWED_HOSTS=127.0.0.1
CSRF_TRUSTED_ORIGINS=https://127.0.0.1:58443
DB_NAME=cafe_staging
DB_USER=cafe_stage
DB_PASSWORD='replace-with-the-staging-database-password'
DB_HOST=127.0.0.1
DB_PORT=55440
CACHE_URL=redis://127.0.0.1:56400/0
CELERY_BROKER_URL=redis://127.0.0.1:56400/1
CELERY_RESULT_BACKEND=redis://127.0.0.1:56400/2
API_NUM_PROXIES=1
TRUST_PROXY_SSL_HEADER=True
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS=False
SECURE_HSTS_PRELOAD=False
ZARINPAL_SANDBOX=True
ZARINPAL_SANDBOX_MERCHANT_ID=00000000-0000-4000-8000-000000000001
ZARINPAL_MERCHANT_ID=
SUBSCRIPTION_ZARINPAL_SANDBOX_MERCHANT_ID=00000000-0000-4000-8000-000000000004
SUBSCRIPTION_ZARINPAL_CALLBACK_ORIGIN=https://127.0.0.1:58443
KAVEH_NEGAR_API_KEY=
KAVEH_NEGAR_SENDER=
```

4. Load the settings from the project root in each terminal, then apply migrations and collect static files once. Run Gunicorn, the Celery worker, and a single Beat process in separate terminals.

```bash
chmod 600 .env.staging
set -a
source .env.staging
set +a

python manage.py migrate --noinput
python manage.py collectstatic --noinput

python -m gunicorn config.wsgi:application --bind 127.0.0.1:58082 --workers 2
python -m celery -A config worker --loglevel=INFO
python -m celery -A config beat --loglevel=INFO
```

5. Configure Nginx to redirect `127.0.0.1:58080` to `https://127.0.0.1:58443`. On the HTTPS listener, serve `/static/` and `/media/` from the staging static and media directories and proxy application requests to `http://127.0.0.1:58082`. Preserve `Host`, set `X-Forwarded-Proto` to `https`, and overwrite `X-Forwarded-For` with the client address. Use a staging TLS certificate with `127.0.0.1` as an IP subject alternative name. For a self-signed local certificate, verify HTTPS with `curl --cacert <certificate-file>`.

### Upgrade an existing staging database for multi-café support

1. Load `.env.staging` as shown above and confirm it targets the staging PostgreSQL database. Pause web and Celery processes that write to the database during the upgrade. Record the counts for categories, menu items, orders, receipts, and payment transactions before migrating.
2. Back up the database and media. Create the PostgreSQL dump in a private directory and check that `pg_restore` can list its contents. See the [recovery runbook](docs/operations.md#back-up-and-rehearse-recovery) for a restore rehearsal.

   ```bash
   umask 077
   staging_backup_dir="$HOME/.local/state/cafe-staging/backups"
   mkdir -p "$staging_backup_dir"
   staging_dump=$(mktemp "$staging_backup_dir/pre-multi-cafe-XXXXXXXX.dump")
   PGPASSWORD="$DB_PASSWORD" pg_dump --host="$DB_HOST" --port="$DB_PORT" \
     --username="$DB_USER" --format=custom --file="$staging_dump" "$DB_NAME" &&
     pg_restore --list "$staging_dump" >/dev/null
   ```

3. Run the migrations and confirm there are no unapplied migrations or missing migration files. Collect static assets for the storefront and owner panel.

   ```bash
   python manage.py migrate --plan
   python manage.py migrate --noinput
   python manage.py migrate --check
   python manage.py makemigrations --check --dry-run
   python manage.py collectstatic --noinput
   ```

4. Compare the counts again before creating test records. Confirm that the existing catalog, orders, and gateway configuration are attached to `shahin` and that existing receipts and transactions still reference the original orders. Restart Gunicorn, the Celery worker, and one Beat process, then check `/health/ready/` over HTTPS and confirm the worker replies to `inspect ping`.

On staging, deploying commit `90115bd` applied 13 migrations to the existing PostgreSQL database. Before test fixtures were added, the staging database still had its original 1 category, 1 menu item, 2 orders, 2 receipts, and 4 payment transactions. The readiness endpoint and Celery worker responded after startup.

### Verify the deployment

With `.env.staging` loaded, run the Django checks and confirm that the Celery worker responds.

```bash
python manage.py check
python manage.py migrate --check
python manage.py makemigrations --check --dry-run
python manage.py test config.tests.ProductionSecuritySettingsTests
python manage.py check --deploy --fail-level WARNING
python -m celery -A config inspect ping
```

The local run passed the migration checks and both production security tests. HTTPS redirection, the HSTS header, the admin's secure CSRF cookie, static file delivery, and Celery Worker and Beat were verified. The strict deployment check reported `security.W005` and `security.W021` because HSTS subdomain coverage and preload were disabled for loopback staging. The same check passed with the CI HSTS settings enabled for a separate rehearsal.

### Zarinpal sandbox results on staging

Follow the [sandbox payment procedure](#testing-payments-with-the-official-zarinpal-sandbox) with `https://127.0.0.1:58443/api/payments/transactions/callback/` as the gateway callback URL. The staging run used an existing test account and left Kavenegar and live payments disabled.

| Scenario | Observed result | Receipts |
|---|---|---:|
| Successful checkout and two callback replays | The HTTPS callback set the order to `paid`. Both replays returned the same reference ID with `already_verified=true`. | 1 |
| Cancellation on a fresh order | The sandbox redirected with `Status=NOK`. The attempt became `failed` and the order remained `unpaid`. | 0 |
| Verification of a new attempt on the same order without completing checkout | The official sandbox rejected verification. The local callback returned HTTP `400` and the order remained `unpaid`. | 0 |
| Successful retry on the same order | The sandbox confirmed the 50,000 Toman payment. The order became `paid` and its receipt was available from the API. Successful callback replays and a late cancellation callback left the receipt count at one. A new payment request returned HTTP `409`. | 1 |

### Two-café isolation and Zarinpal sandbox results

The multi-café staging run provisioned two test cafés with distinct menus, separate owner accounts, and a shared customer account. Each café used its own Zarinpal sandbox gateway with a callback at `/api/cafes/<cafe_slug>/payments/transactions/callback/`. Each owner started the subscription checkout using the panel's API and authenticated session. Subscriptions used the platform sandbox merchant and returned through `/api/cafes/<cafe_slug>/subscription/callback/`. Kavenegar OTP and live payments were disabled.

| Scenario | Observed result on staging |
|---|---|
| Menu isolation | Each storefront and menu API returned only its café's items. Looking up the other café's item returned HTTP `404`. Trying to order that item returned HTTP `400`. |
| Order isolation | The shared customer's order list was scoped to the selected café. Looking up the other café's order or starting payment for it returned HTTP `404`. |
| Order checkout and receipts | The official sandbox confirmed both orders, for 25,000 and 35,000 Toman. Each order became `paid` and had exactly one receipt after callback replay. Sending the callback to the other café returned HTTP `400`. |
| Subscription renewal | Both owners completed sandbox checkout. Each café's expiry moved forward exactly 30 days from its previous expiry, with no change to the other café. Starting a renewal as the other café's owner returned HTTP `403`. Callback replay kept one paid term per café. |

Initial sandbox requests returned HTTP `503` from the application because it could not complete the connection to the provider. A later run completed both order payments and both renewals. The 94 automated tests also passed on a separate PostgreSQL test database.

## Production Notes

See the [deployment and recovery runbook](docs/operations.md) for custom-domain setup, readiness checks, database backup and restore, and monitoring.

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
