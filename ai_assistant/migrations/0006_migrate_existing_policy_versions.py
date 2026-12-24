from datetime import date

from django.db import migrations


def create_initial_policy_versions(apps, schema_editor):
    PolicyDocument = apps.get_model("ai_assistant", "PolicyDocument")
    PolicyVersion = apps.get_model("ai_assistant", "PolicyVersion")

    today = date.today()

    for policy in PolicyDocument.objects.all().iterator():

        if PolicyVersion.objects.filter(
            policy_id=policy.pk,
            version_number=1,
        ).exists():
            continue

        file_name = policy.file.name if policy.file else ""

        if not policy.is_active:
            version_status = "inactive"
        elif policy.effective_date and policy.effective_date > today:
            version_status = "scheduled"
        elif policy.expiry_date and policy.expiry_date < today:
            version_status = "expired"
        else:
            version_status = "active"

        PolicyVersion.objects.create(
            policy_id=policy.pk,
            version_number=1,
            file=file_name,
            extracted_text=policy.extracted_text or "",
            status=version_status,
            effective_date=policy.effective_date,
            expiry_date=policy.expiry_date,
            created_by_id=policy.uploaded_by_id,
        )

        policy.status = version_status
        policy.is_active = version_status == "active"
        policy.save(update_fields=["status", "is_active"])


class Migration(migrations.Migration):

    dependencies = [
        ("ai_assistant", "0005_policydocument_effective_date_and_more"),
    ]

    operations = [
        migrations.RunPython(
            create_initial_policy_versions,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
