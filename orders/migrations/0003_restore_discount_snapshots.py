from django.db import migrations
from django.db.models import OuterRef, Subquery


def restore_discount_snapshots(apps, schema_editor):
    order = apps.get_model('orders', 'Order')
    usage = apps.get_model('discounts', 'DiscountCodeUsage')
    database = schema_editor.connection.alias
    latest_usage = usage.objects.using(database).filter(order_id=OuterRef('pk')).order_by('-used_at', '-pk')
    order.objects.using(database).alias(
        recorded_discount=Subquery(latest_usage.values('discount_code_id')[:1]),
    ).filter(discount_code_id__isnull=True, recorded_discount__isnull=False).update(
        discount_code_id=Subquery(latest_usage.values('discount_code_id')[:1]),
        discount=Subquery(latest_usage.values('discount_amount')[:1]),
    )


class Migration(migrations.Migration):
    dependencies = [
        ('orders', '0002_order_delivery_address_order_delivery_method_and_more'),
        ('discounts', '0002_alter_discountcode_discount_value_and_more'),
    ]
    operations = [migrations.RunPython(restore_discount_snapshots, migrations.RunPython.noop)]
