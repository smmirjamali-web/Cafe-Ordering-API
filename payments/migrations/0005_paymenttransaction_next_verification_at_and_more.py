from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('orders', '0002_order_delivery_address_order_delivery_method_and_more'),
        ('payments', '0004_paymentreservationresolution'),
    ]

    operations = [
        migrations.AddField(
            model_name='paymenttransaction',
            name='next_verification_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='paymenttransaction',
            name='verification_attempts',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddIndex(
            model_name='paymenttransaction',
            index=models.Index(fields=['status', 'next_verification_at'], name='pay_verification_due_idx'),
        ),
    ]
