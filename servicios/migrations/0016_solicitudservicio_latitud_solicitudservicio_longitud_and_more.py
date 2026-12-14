from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('servicios', '0015_pago_mercadopago_idempotency_key'),
    ]

    operations = [
        migrations.AddField(
            model_name='solicitudservicio',
            name='latitud',
            field=models.DecimalField(
                max_digits=10,
                decimal_places=7,
                null=True,
                blank=True
            ),
        ),
        migrations.AddField(
            model_name='solicitudservicio',
            name='longitud',
            field=models.DecimalField(
                max_digits=10,
                decimal_places=7,
                null=True,
                blank=True
            ),
        ),
    ]