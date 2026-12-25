from django.db import migrations


def backfill_payment_receipts(apps, schema_editor):
    payment_transaction = apps.get_model('payments', 'PaymentTransaction')
    payment = apps.get_model('orders', 'Payment')
    database = schema_editor.connection.alias
    completed = payment_transaction.objects.using(database).filter(
        status='success', order__payment_status='paid',
    ).order_by('verified_at', 'pk')
    for record in completed.iterator(chunk_size=1000):
        payment.objects.using(database).get_or_create(
            order_id=record.order_id,
            defaults={
                'amount': record.amount,
                'method': 'card',
                'is_successful': True,
                'transaction_id': f'gateway:{record.pk}',
            },
        )


class Migration(migrations.Migration):
    dependencies = [('payments', '0005_paymenttransaction_next_verification_at_and_more')]
    operations = [migrations.RunPython(backfill_payment_receipts, migrations.RunPython.noop)]
