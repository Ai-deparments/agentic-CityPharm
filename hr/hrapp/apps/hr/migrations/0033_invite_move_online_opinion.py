# The interview's next steps (01.12, the owner's words after a live chat): the candidate asks for another day — the
# invitation waits as MOVE with the day / time they asked for (wish_*), until HR chooses in the HR bot; an interview
# held online in Google Meet (mode ONLINE, the space and its link, whether it is a demonstration one, the transcript's
# review state); on the card where the person lives and the format they prefer, the recruiter's own view after the
# conversation (opinion) and after the online interview (meet_opinion). MOVE is one of the open statuses: the one-open
# rule and the status check are made again with it. Every column has a default: no row needs filling.
#
# Ported from the template's other line (its hr 0027, 02.12); numbered 0033, after 0032_interview_invite.

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0032_interview_invite'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='interviewinvite',
            name='hr_interview_invite_status',
        ),
        migrations.RemoveConstraint(
            model_name='interviewinvite',
            name='hr_interview_invite_one_open',
        ),
        migrations.AddField(
            model_name='candidatecard',
            name='home_area',
            field=models.TextField(blank=True, default='', help_text="where the person lives (district / town), in their words, asked once at the end of the conversation: only for the interview's format, never a filter or a reason"),
        ),
        migrations.AddField(
            model_name='candidatecard',
            name='meet_opinion',
            field=models.JSONField(blank=True, default=dict, help_text="the same view from the online interview's Google Meet transcript (yollash/meet_review.py)"),
        ),
        migrations.AddField(
            model_name='candidatecard',
            name='opinion',
            field=models.JSONField(blank=True, default=dict, help_text="the recruiter's own view after the conversation (yollash/opinion.py): strengths, risks, recommend, why, score, basis — a hint, never a decision"),
        ),
        migrations.AddField(
            model_name='candidatecard',
            name='prefers',
            field=models.TextField(blank=True, default='', help_text='OFFICE | ONLINE: the interview format the person prefers ("" = not said)'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='meet_checked_at',
            field=models.DateTimeField(blank=True, help_text='online: the transcript last looked for', null=True),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='meet_demo',
            field=models.BooleanField(default=False, help_text='online: a demonstration link (no Google account connected)'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='meet_link',
            field=models.TextField(blank=True, default='', help_text="online: the meeting's link"),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='meet_space',
            field=models.TextField(blank=True, default='', help_text='online: the Google Meet space (spaces/…)'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='meet_state',
            field=models.TextField(blank=True, default='', help_text='online, after the meeting: WAIT (its transcript is looked for) | DONE (reviewed) | NONE (no transcript came)'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='mode',
            field=models.TextField(choices=[('OFFICE', 'At a branch'), ('ONLINE', 'Online (Google Meet)')], default='OFFICE', help_text='at a branch or online (Google Meet)'),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='wish_at',
            field=models.TimeField(blank=True, help_text='the time the candidate asked for, when they said one', null=True),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='wish_day',
            field=models.DateField(blank=True, help_text='the day the candidate asked for (MOVE), read by code', null=True),
        ),
        migrations.AddField(
            model_name='interviewinvite',
            name='wish_note',
            field=models.TextField(blank=True, default='', help_text='what the candidate wrote about it, trimmed'),
        ),
        migrations.AlterField(
            model_name='interviewinvite',
            name='status',
            field=models.TextField(choices=[('NEW', 'The conversation is over: HR is to be told'), ('TOLD', 'HR was told (the summary with its buttons)'), ('PICKING', 'One HR person is choosing the branch, the host and the time'), ('SENDING', "HR confirmed: the candidate's door sends it"), ('SENT', 'Sent to the candidate'), ('FAILED', 'Could not reach the candidate'), ('CANCELLED', 'Not wanted any more (decided on the web, the person left)'), ('REJECTED', 'HR rejected the candidate from the bot'), ('MOVE', 'The candidate asks for another day (wish_day / wish_at): HR is to choose')], default='NEW'),
        ),
        migrations.AddIndex(
            model_name='interviewinvite',
            index=models.Index(fields=['mode', 'meet_state', 'day'], name='hr_interview_invite_meet'),
        ),
        migrations.AddConstraint(
            model_name='candidatecard',
            constraint=models.CheckConstraint(condition=models.Q(('prefers__in', ['', 'OFFICE', 'ONLINE'])), name='hr_candidate_card_prefers'),
        ),
        migrations.AddConstraint(
            model_name='interviewinvite',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['NEW', 'TOLD', 'PICKING', 'SENDING', 'SENT', 'FAILED', 'CANCELLED', 'REJECTED', 'MOVE'])), name='hr_interview_invite_status'),
        ),
        migrations.AddConstraint(
            model_name='interviewinvite',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['NEW', 'TOLD', 'PICKING', 'SENDING', 'MOVE'])), fields=('candidate',), name='hr_interview_invite_one_open'),
        ),
        migrations.AddConstraint(
            model_name='interviewinvite',
            constraint=models.CheckConstraint(condition=models.Q(('mode__in', ['OFFICE', 'ONLINE'])), name='hr_interview_invite_mode'),
        ),
        migrations.AddConstraint(
            model_name='interviewinvite',
            constraint=models.CheckConstraint(condition=models.Q(('meet_state__in', ['', 'WAIT', 'DONE', 'NONE'])), name='hr_interview_invite_meet_state'),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
