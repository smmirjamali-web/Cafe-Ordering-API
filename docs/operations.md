# Multi-café deployment and recovery

The application uses one Django deployment and a shared PostgreSQL schema. The café ID owns catalog categories, tables, guests, orders, discounts, gateway configurations, and message templates. Items inherit the café through their category. Transactions, receipts, and notifications inherit it through their order. Authentication accounts are shared, while café roles and guest records belong to individual cafés.

PostgreSQL additionally checks that an order and its table or guest belong to the same café, and validates the café of each line item on insert or reassignment. Schedule the constraint migration in a maintenance window for a large database, since it checks existing rows.

## Deploy

1. Start PostgreSQL and Redis on private network addresses. Configure Django and Celery from the same environment. Use a dedicated application database role, keep secrets outside the checkout, and restrict access to PostgreSQL and Redis.
2. Set `DEBUG=False`, allowed hosts, trusted CSRF origins, and the relevant CORS origins. Configure the proxy to overwrite the forwarded scheme and client IP before enabling `TRUST_PROXY_SSL_HEADER`. Run Django under Gunicorn or your production WSGI server.
3. Back up PostgreSQL and media. Restore the database into an isolated environment and run the new migrations there before upgrading the target. Then run the deployment commands with the target's environment loaded.

```bash
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py migrate --check
python manage.py check --deploy --fail-level WARNING
python manage.py spectacular --validate --file openapi.yaml
```

Serve static files from `STATIC_ROOT` and keep `MEDIA_ROOT` on persistent storage. Start the Celery worker and one Beat process. Use the worker ping and its logs to confirm that scheduled tasks are consumed.

The shared storefront opens at `/c/<cafe_slug>/`; owners sign in to the platform at `/manage/`. To connect a custom domain or subdomain, verify ownership, configure DNS and TLS at the reverse proxy, and add the hostname to `ALLOWED_HOSTS`. Set `CAFE_DOMAIN_ROUTING=True` and reserve your central management host in `CAFE_PLATFORM_HOSTS`. Activate the corresponding **Cafe Domain** record as a platform superuser after DNS and TLS checks pass. The registered host serves its café at `/`. Keep subscription checkout callbacks on the platform HTTPS origin.

Keep subscription checkout on the platform's sandbox merchant until the real-payment rollout is authorized. The storefront uses the café-specific API for guest orders. Each café's order payment configuration is managed separately. Resolve outstanding payment reservations before retiring gateway credentials.

## Back up and rehearse recovery

Configure `PGSERVICE` or the usual PostgreSQL connection environment for the source database, using a protected credential file or the deployment secret store. Write dumps to private storage. Run the restore commands against a separate PostgreSQL instance or an explicitly disposable database after selecting its connection parameters.

```bash
umask 077
backup_file="cafe-$(date -u +%Y%m%dT%H%M%SZ).dump"
pg_dump --format=custom --file="$backup_file"
pg_restore --list "$backup_file" >/dev/null

createdb cafe_restore_check
pg_restore --exit-on-error --single-transaction --no-owner --no-privileges \
  --dbname=cafe_restore_check "$backup_file"
```

Point Django at the restored database. Check that café, order, and payment counts match the backup and verify a sample order against its receipt and café. Run migrations and the deployment checks on that copy. Practise the same restoration process for uploaded logos and menu images. Track backup age and the most recent successful restore rehearsal.

## Monitor

- Probe `/health/live/` for HTTP process availability and `/health/ready/` for database and configured cache connectivity. Readiness returns HTTP 503 when either dependency fails.
- Monitor 5xx rates, latency, and task consumption separately. Responses include `X-Request-ID`. Application logs include this ID, the route name, method, status, and duration for slow or failed requests.
- Alert on Celery worker failures, accumulated outbox events, pending payment verifications, and backups that exceed your recovery window. Use a worker heartbeat or `python -m celery -A config inspect ping` alongside the HTTP probes.
- Confirm that ingress access logs omit query strings on payment callbacks, which contain provider authorities. Restrict access to payment reconciliation records and operational logs.
