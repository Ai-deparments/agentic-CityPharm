# The interview invitation after the recruiter's conversation (ported from the template's other line, its hr 0021, 02.12):
# hr_interview_invite; an office's way (directions, a picture, a video) and an employee's photo sent to the candidate;
# the candidate activity INVITED. Numbered 0032, after 0031_tuzilma (0024–0030 are the parallel lines' numbers).
# Only adds a table and columns with defaults; the way back over the HR lines is checked first (_back_guard.py).

import django.db.models.deletion
from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0031_tuzilma'),
    ]

    operations = [
        migrations.CreateModel(
            name='InterviewInvite',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.TextField(choices=[('NEW', 'The conversation is over: HR is to be told'), ('TOLD', 'HR was told (the summary with its buttons)'), ('PICKING', 'One HR person is choosing the branch, the host and the time'), ('SENDING', "HR confirmed: the candidate's door sends it"), ('SENT', 'Sent to the candidate'), ('FAILED', 'Could not reach the candidate'), ('CANCELLED', 'Not wanted any more (decided on the web, the person left)'), ('REJECTED', 'HR rejected the candidate from the bot')], default='NEW')),
                ('step', models.TextField(blank=True, default='', help_text='OFFICE | HOST | DAY | TIME | CONFIRM | REASON while PICKING')),
                ('page', models.PositiveSmallIntegerField(default=0)),
                ('by_telegram_id', models.BigIntegerField(blank=True, help_text='the HR person who took it (staff, not the candidate)', null=True)),
                ('by_name', models.TextField(blank=True, default='')),
                ('day', models.DateField(blank=True, null=True)),
                ('at', models.TimeField(blank=True, null=True)),
                ('sent_parts', models.JSONField(blank=True, default=list, help_text='the parts the candidate got already (never twice)')),
                ('tries', models.PositiveSmallIntegerField(default=0)),
                ('error', models.TextField(blank=True, default='')),
                ('told_at', models.DateTimeField(blank=True, null=True)),
                ('sent_at', models.DateTimeField(blank=True, null=True)),
                ('reported_at', models.DateTimeField(blank=True, help_text='the HR person told it reached the candidate', null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'hr_interview_invite',
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.RemoveConstraint(
            model_name='candidateactivity',
            name='hr_candidate_activity_kind',
        ),
        migrations.AddField(
            model_name='employeeprofile',
            name='photo',
            field=models.TextField(blank=True, default='', help_text="the person's photo (hr/files.py stored name): shown in the cabinet and sent to a candidate this person meets (recruitment/yollash/taklif.py)"),
        ),
        migrations.AddField(
            model_name='office',
            name='directions',
            field=models.TextField(blank=True, default='', help_text="how to get there, in the company's words"),
        ),
        migrations.AddField(
            model_name='office',
            name='guide_image',
            field=models.TextField(blank=True, default='', help_text='a picture of the way: hr/files.py stored name'),
        ),
        migrations.AddField(
            model_name='office',
            name='guide_video',
            field=models.TextField(blank=True, default='', help_text='a video of the way (≤ 50 MB): hr/files.py stored name'),
        ),
        migrations.AlterField(
            model_name='candidateactivity',
            name='kind',
            field=models.TextField(choices=[('STAGE_MOVED', 'Stage moved'), ('EMAIL_SENT', 'Email sent'), ('EVALUATED', 'Evaluated'), ('CREATED', 'Created'), ('COMMENTED', 'Commented'), ('INVITED', 'Invited to an interview')]),
        ),
        migrations.AddConstraint(
            model_name='candidateactivity',
            constraint=models.CheckConstraint(condition=models.Q(('kind__in', ['STAGE_MOVED', 'EMAIL_SENT', 'EVALUATED', 'CREATED', 'COMMENTED', 'INVITED'])), name='hr_candidate_activity_kind'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='candidate',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='invites', to='hr.candidate'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='host',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='hr.employeeprofile'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='office',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='hr.office'),
        ),
        migrations.AddIndex(
            model_name='interviewinvite',
            index=models.Index(fields=['status', 'updated_at'], name='hr_interview_invite_queue'),
        ),
        migrations.AddConstraint(
            model_name='interviewinvite',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['NEW', 'TOLD', 'PICKING', 'SENDING', 'SENT', 'FAILED', 'CANCELLED', 'REJECTED'])), name='hr_interview_invite_status'),
        ),
        migrations.AddConstraint(
            model_name='interviewinvite',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['NEW', 'TOLD', 'PICKING', 'SENDING'])), fields=('candidate',), name='hr_interview_invite_one_open'),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
