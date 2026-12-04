# A selfie at «Keldim» and «Ketdim» in the Mini App (owner 21.11): the setting (on by default) and, on each session, the
# stored file's name of the photo taken at the check-in and at the check-out (the bytes are a file in the company's HR
# files folder, never in the database).

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0019_attendance_checkin'),
    ]

    operations = [
        migrations.AddField(
            model_name='attendancesettings',
            name='photo_required',
            field=models.BooleanField(default=True, help_text="«Keldim» and «Ketdim» in the Mini App need a selfie from the front camera (owner 21.11); the photo is a file in the company's HR files, its name on the session"),
        ),
        migrations.AddField(
            model_name='attendancesession',
            name='in_photo',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='attendancesession',
            name='out_photo',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
