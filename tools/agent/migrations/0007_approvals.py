"""Approvals (the asker's yes before an ``external`` function runs) and an
org policy's ``max_risk`` that can be left unchosen.

Before this, the instance allowed ``read`` only, so a policy row's ``read``
was never a choice: rows created for other reasons (a Discord guest level)
would otherwise stop Mylo fetching anything for that lab. They become
``""`` (not chosen); an org that wants Mylo to read only sets ``read`` again.
"""

from django.db import migrations, models


def unchosen(apps, schema_editor):
    Policy = apps.get_model("agent", "AgentOrgPolicy")
    Policy.objects.filter(max_risk="read").update(max_risk="")


class Migration(migrations.Migration):
    dependencies = [
        ("agent", "0006_org_policy_guest_default"),
    ]

    operations = [
        migrations.AlterField(
            model_name="agentorgpolicy",
            name="max_risk",
            field=models.CharField(blank=True, default="", max_length=12),
        ),
        migrations.AlterField(
            model_name="agentevent",
            name="type",
            field=models.CharField(
                choices=[
                    ("user", "user"),
                    ("recall", "recall"),
                    ("thinking", "thinking"),
                    ("assistant", "assistant"),
                    ("tool_call", "tool_call"),
                    ("tool_result", "tool_result"),
                    ("question", "question"),
                    ("answer", "answer"),
                    ("todos", "todos"),
                    ("usage", "usage"),
                    ("compact", "compact"),
                    ("note", "note"),
                    ("error", "error"),
                    ("state", "state"),
                    ("verdict", "verdict"),
                    ("approval", "approval"),
                    ("approval_reply", "approval_reply"),
                ],
                max_length=16,
            ),
        ),
        migrations.RunPython(unchosen, migrations.RunPython.noop),
    ]
