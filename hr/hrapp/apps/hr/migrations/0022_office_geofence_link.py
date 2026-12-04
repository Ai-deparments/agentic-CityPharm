# The office's point on the map is set in the office's own form (owner 24.11, Settings → Offices): its geofence is the
# attendance place tied to it (AttendanceLocation.office). The Davomat panel used to save a place by the office's name
# only, without the tie, so the Mini App's geofence (checkin.branch_points: by office) never saw it. This ties every
# live place still without an office to the office of the same name (CITY MALL → the office CITY MALL); nothing else
# changes, no column is added, existing points and radii stay as they are. Going back leaves the ties (harmless); the
# way back over the HR lines is checked first, as the newest migration's last operation (_back_guard.py).

from django.db import migrations

from ._back_guard import refuse_going_back


def tie_places_to_offices(apps, schema_editor):
    Office = apps.get_model("hr", "Office")
    AttendanceLocation = apps.get_model("hr", "AttendanceLocation")
    db = schema_editor.connection.alias                  # the store's own database, not the settings' default
    offices = dict(Office.objects.using(db).values_list("name", "id"))
    for place in AttendanceLocation.objects.using(db).filter(office__isnull=True, deleted_at__isnull=True):
        office_id = offices.get(place.name)
        if office_id is not None:
            AttendanceLocation.objects.using(db).filter(pk=place.pk).update(office_id=office_id)


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0021_recruiter_lessons'),
    ]

    operations = [
        migrations.RunPython(tie_places_to_offices, migrations.RunPython.noop),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
