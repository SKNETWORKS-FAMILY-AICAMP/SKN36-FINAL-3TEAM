from django.db import migrations, models


class Migration(migrations.Migration):
    """녹음 최대 길이를 60초에서 120초로 늘린다. 이미 저장한 녹음은 모두 60초 이하라 그대로 맞는다."""

    dependencies = [("practice", "0001_initial")]

    operations = [
        migrations.RemoveConstraint(model_name="recording", name="practice_recording_duration_valid"),
        migrations.AddConstraint(
            model_name="recording",
            constraint=models.CheckConstraint(
                condition=models.Q(("duration_ms__gte", 1), ("duration_ms__lte", 120000)),
                name="practice_recording_duration_valid",
            ),
        ),
    ]
