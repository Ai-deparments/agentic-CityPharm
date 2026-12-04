# The recruiter's settings (04.12): its everyday chat words (yollash/sozlar.py), the company's competitors (checked by
# code against the places a candidate worked, yollash/tajriba.py) and the company's own online-meeting link («Onlayn
# uchrashuvga chaqirish»). Only adds, each with an empty default: going back drops nothing anyone relied on before.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0042_vazifa_arxiv_jurnal'),
    ]

    operations = [
        migrations.AddField(
            model_name='recruitingsettings',
            name='recruiter_words',
            field=models.JSONField(blank=True, default=dict, help_text='the recruiter\'s everyday chat words (yollash/sozlar.py): {"uz": [...], "ru": [...], "address": [...]}; a missing key = the defaults'),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='competitors',
            field=models.JSONField(blank=True, default=list, help_text='the company\'s competitors: [{"name": ..., "variants": [other spellings]}] — after the interview the code checks the places a candidate worked against them (yollash/tajriba.py)'),
        ),
        migrations.AddField(
            model_name='recruitingsettings',
            name='meet_link',
            field=models.TextField(blank=True, default='', help_text="the company's own online-meeting link (Google Meet, Zoom…): «Onlayn uchrashuvga chaqirish» sends it; empty = a Google Meet room is made per interview (meet.py)"),
        ),
    ]
