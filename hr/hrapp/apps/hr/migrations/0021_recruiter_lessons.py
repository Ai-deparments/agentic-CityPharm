# The recruiter learns from its own dialogs (owner 24.11, «agent o'z xatolaridan o'rgansin»): the lessons it draws
# (yollash/darslar.py) and the company's switch «accept lessons myself» (off by default) with the last nightly review.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0020_attendance_photo'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='recruitingsettings',
            name='lessons_auto',
            field=models.BooleanField(default=False, help_text="the recruiter's own lessons (yollash/darslar.py) are accepted after the code's check alone; off = HR or the owner accepts each one"),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='lessons_ran_at',
            field=models.DateTimeField(blank=True, null=True, help_text='the last nightly review of the dialogs'),
        ),
        migrations.CreateModel(
            name='RecruiterLesson',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('rule', models.TextField()),
                ('example', models.TextField(blank=True, default='')),
                ('status', models.TextField(choices=[('PROPOSED', 'Proposed'), ('ACCEPTED', 'Accepted'), ('REJECTED', 'Rejected'), ('OFF', 'Switched off')], default='PROPOSED')),
                ('signals', models.JSONField(blank=True, default=list, help_text="the code's signals the lesson came from: [kind]")),
                ('auto', models.BooleanField(default=False, help_text="accepted by the company's «accept lessons myself» setting")),
                ('decided_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('candidate', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='hr.candidate')),
                ('chat', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='hr.botchat')),
                ('decided_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'hr_recruiter_lesson',
                'ordering': ['-created_at', '-id'],
                'indexes': [models.Index(fields=['status', '-created_at'], name='hr_recruiter_lesson_status_i')],
                'constraints': [models.CheckConstraint(condition=models.Q(('status__in', ['PROPOSED', 'ACCEPTED', 'REJECTED', 'OFF'])), name='hr_recruiter_lesson_status')],
            },
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
