# The materials line's second review (2026-11-18, decision 018 → Materials and lessons → second round): a lesson keeps
# since when the bot's message of its test has not reached the person (`unsent_at`), so the minute tick sends it again
# and no agent is ever handed the result instead; a question keeps the person's message that carried its answer
# (`answer_message_id`), so the same text sent again after a failed turn is never the next question's answer. Nullable
# columns and a partial index: nothing is rewritten, and going back drops them.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('hr', '0009_merge_0007_payroll_fix_0008_yollash_fix'),
    ]

    operations = [
        migrations.AddField(
            model_name='lessonquestion',
            name='answer_message_id',
            field=models.BigIntegerField(blank=True, help_text="the person's message (conversations) that carried the answer: the same text sent again after its turn failed is this answer, never the next question's", null=True),
        ),
        migrations.AddField(
            model_name='lesson',
            name='unsent_at',
            field=models.DateTimeField(blank=True, help_text="since when the bot's message of the test (the first question, the feedback and the next one, or the result) has not reached the person: the minute tick sends what they should see again", null=True),
        ),
        migrations.AddIndex(
            model_name='lesson',
            index=models.Index(condition=models.Q(('unsent_at__isnull', False)), fields=['unsent_at'], name='hr_lesson_unsent'),
        ),
    ]
