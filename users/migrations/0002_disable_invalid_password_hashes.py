from django.contrib.auth.hashers import identify_hasher, is_password_usable, make_password
from django.db import migrations


def disable_invalid_password_hashes(apps, schema_editor):
    user_model = apps.get_model('users', 'CustomUser')
    users = user_model.objects.using(schema_editor.connection.alias)
    for user in users.only('pk', 'password').iterator(chunk_size=1000):
        if not is_password_usable(user.password):
            continue
        try:
            identify_hasher(user.password)
        except ValueError:
            users.filter(pk=user.pk, password=user.password).update(password=make_password(None))


class Migration(migrations.Migration):
    dependencies = [('users', '0001_initial')]
    operations = [migrations.RunPython(disable_invalid_password_hashes, migrations.RunPython.noop)]
