import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('discounts', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='discountcode',
            name='discount_value',
            field=models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(0)], verbose_name='مقدار تخفیف'),
        ),
        migrations.AlterField(
            model_name='discountcode',
            name='max_discount_amount',
            field=models.DecimalField(blank=True, decimal_places=0, max_digits=10, null=True, validators=[django.core.validators.MinValueValidator(0)], verbose_name='حداکثر تخفیف (تومان)'),
        ),
        migrations.AlterField(
            model_name='discountcode',
            name='min_order_amount',
            field=models.DecimalField(decimal_places=0, default=0, max_digits=10, validators=[django.core.validators.MinValueValidator(0)], verbose_name='حداقل مبلغ سفارش'),
        ),
        migrations.AlterField(
            model_name='discountcodeusage',
            name='order_id',
            field=models.BigIntegerField(blank=True, db_index=True, null=True, verbose_name='شماره سفارش'),
        ),
    ]
