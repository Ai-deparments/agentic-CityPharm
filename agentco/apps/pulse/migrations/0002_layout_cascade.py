"""An account removed takes its layout with it, in the database itself (Django 5.2 only emulates CASCADE, and adds a
foreign key at the end of the migration that makes it: so this is its own step)."""

from django.db import migrations

SQL = """
DO $$ DECLARE n text; BEGIN
  SELECT conname INTO n FROM pg_constraint WHERE conrelid = 'pulse_layouts'::regclass AND contype = 'f';
  IF n IS NOT NULL THEN EXECUTE format('ALTER TABLE pulse_layouts DROP CONSTRAINT %I', n); END IF;
END $$;
ALTER TABLE pulse_layouts ADD CONSTRAINT pulse_layouts_user_id_fk FOREIGN KEY (user_id) REFERENCES web_users (id)
  ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;
"""


class Migration(migrations.Migration):
    dependencies = [("pulse", "0001_initial")]
    operations = [migrations.RunSQL(sql=SQL, reverse_sql=migrations.RunSQL.noop)]
