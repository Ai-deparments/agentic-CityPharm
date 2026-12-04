# Incoming candidates go to the recruiter's own account (the owner, 2026-11-19): the account's @username, read from the
# account, is kept so every text that tells a person where to write gives t.me/<it> (`recruiter_username`); and the
# account's Telegram folders by the card's status (yollash/papkalar.py) remember which folders are ours (`tg_folders`:
# {status: folder id}), so the owner's own folders are never touched. Undoing it drops the two columns. As the newest HR
# migration it holds the check of the way back first (_back_guard.py, like 0013–0015).

from django.db import migrations, models

from ._back_guard import refuse_going_back


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0015_outbound_vacancy'),
    ]

    operations = [
        migrations.AddField(
            model_name='recruitingsettings',
            name='recruiter_username',
            field=models.TextField(blank=True, default='', help_text="the recruiter account's @username, read from the "
                                   "account itself: the link candidates are given (t.me/<it>)"),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='tg_folders',
            field=models.JSONField(blank=True, default=dict, help_text="our Telegram folders on the account: {status: "
                                   "folder id} (yollash/papkalar.py); the owner's own folders are never listed here"),
        ),
        migrations.RunPython(migrations.RunPython.noop, refuse_going_back),   # the last op: undone first
    ]
