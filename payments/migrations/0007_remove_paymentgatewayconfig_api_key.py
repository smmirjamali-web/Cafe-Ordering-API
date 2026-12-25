from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0006_backfill_payment_receipts'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='paymentgatewayconfig',
            name='api_key',
        ),
    ]
