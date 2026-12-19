
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        (
            'matches',
            '0008_alter_team_options_team_league_alter_team_short_name_and_more',
        ),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AddField(
                    model_name='match',
                    name='team_a_ref',
                    field=models.ForeignKey(
                        blank=True,
                        db_column='team_a_new_id',
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name='matches_as_team_a',
                        to='matches.team',
                    ),
                ),
                migrations.AddField(
                    model_name='match',
                    name='team_b_ref',
                    field=models.ForeignKey(
                        blank=True,
                        db_column='team_b_new_id',
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name='matches_as_team_b',
                        to='matches.team',
                    ),
                ),
            ],
        ),
    ]
