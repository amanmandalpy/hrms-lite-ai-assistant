from io import BytesIO
from pathlib import Path

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from pypdf import PdfReader

from ai_assistant.models import PolicyDocument, PolicyVersion

MAX_POLICY_SIZE = 5 * 1024 * 1024  # 5 MB


# ==========================================================
# POLICY LIFECYCLE MANAGEMENT
# ==========================================================


def refresh_policy_lifecycle(today=None):
    """
    Synchronize policy and version lifecycle statuses.

    Rules:
    - Scheduled becomes Active when effective date is reached.
    - Previous Active version becomes Expired when replaced.
    - Active becomes Expired after its expiry date.
    - Expiry date is inclusive.
    - Inactive and Draft versions are never auto-published.
    """

    if today is None:
        today = timezone.localdate()

    with transaction.atomic():
        policies = PolicyDocument.objects.select_for_update().all()

        for policy in policies:

            # Manually deactivated policies must remain inactive.
            if policy.status == PolicyDocument.Status.INACTIVE:
                continue

            versions = PolicyVersion.objects.filter(policy=policy).order_by(
                "-version_number"
            )

            # Expire active versions whose expiry date has passed.
            versions.filter(
                status=PolicyVersion.Status.ACTIVE,
                expiry_date__lt=today,
            ).update(status=PolicyVersion.Status.EXPIRED)

            # Find scheduled versions whose effective date has arrived.
            due_versions = list(
                versions.filter(status=PolicyVersion.Status.SCHEDULED).filter(
                    Q(effective_date__isnull=True) | Q(effective_date__lte=today)
                )
            )

            for due_version in due_versions:

                # Never activate an already expired version.
                if (
                    due_version.expiry_date is not None
                    and due_version.expiry_date < today
                ):
                    PolicyVersion.objects.filter(
                        pk=due_version.pk,
                        status=PolicyVersion.Status.SCHEDULED,
                    ).update(status=PolicyVersion.Status.EXPIRED)
                    continue

                # Expire the previous active version.
                versions.exclude(pk=due_version.pk).filter(
                    status=PolicyVersion.Status.ACTIVE
                ).update(status=PolicyVersion.Status.EXPIRED)

                # Activate the scheduled version.
                PolicyVersion.objects.filter(
                    pk=due_version.pk,
                    status=PolicyVersion.Status.SCHEDULED,
                ).update(status=PolicyVersion.Status.ACTIVE)

            # Fetch the actual current active version.
            active_version = versions.filter(status=PolicyVersion.Status.ACTIVE).first()

            scheduled_exists = versions.filter(
                status=PolicyVersion.Status.SCHEDULED
            ).exists()

            if active_version:
                new_status = PolicyDocument.Status.ACTIVE
                new_effective_date = active_version.effective_date
                new_expiry_date = active_version.expiry_date

            elif scheduled_exists:
                new_status = PolicyDocument.Status.SCHEDULED

                scheduled_version = versions.filter(
                    status=PolicyVersion.Status.SCHEDULED
                ).first()

                new_effective_date = scheduled_version.effective_date
                new_expiry_date = scheduled_version.expiry_date

            else:
                latest_version = versions.first()

                if latest_version:
                    new_status = latest_version.status
                    new_effective_date = latest_version.effective_date
                    new_expiry_date = latest_version.expiry_date
                else:
                    new_status = policy.status
                    new_effective_date = policy.effective_date
                    new_expiry_date = policy.expiry_date

            new_is_active = new_status == PolicyDocument.Status.ACTIVE

            # Synchronize policy status and dates with its current version.
            if (
                policy.status != new_status
                or policy.is_active != new_is_active
                or policy.effective_date != new_effective_date
                or policy.expiry_date != new_expiry_date
            ):
                PolicyDocument.objects.filter(pk=policy.pk).update(
                    status=new_status,
                    is_active=new_is_active,
                    effective_date=new_effective_date,
                    expiry_date=new_expiry_date,
                )


# ==========================================================
# ACTIVE POLICY CONTEXT FOR AI
# ==========================================================


def get_active_policy_context(today=None):
    """
    Return only currently effective, non-expired Active versions.
    """

    if today is None:
        today = timezone.localdate()

    refresh_policy_lifecycle(today=today)

    versions = (
        PolicyVersion.objects.filter(
            status=PolicyVersion.Status.ACTIVE,
            policy__status=PolicyDocument.Status.ACTIVE,
            policy__is_active=True,
        )
        .exclude(extracted_text="")
        .filter(Q(effective_date__isnull=True) | Q(effective_date__lte=today))
        .filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=today))
        .select_related(
            "policy",
            "policy__category",
        )
        .order_by(
            "policy__title",
            "-version_number",
        )
    )

    policy_context = []

    for version in versions:

        policy = version.policy

        category_name = policy.category.name if policy.category else "Uncategorized"

        policy_context.append(
            f"Policy Title: {policy.title}\n"
            f"Category: {category_name}\n"
            f"Version: {version.version_number}\n"
            f"Effective Date: "
            f"{version.effective_date or 'Immediately'}\n"
            f"Expiry Date: "
            f"{version.expiry_date or 'No expiry'}\n"
            f"Policy Content:\n"
            f"{version.extracted_text}"
        )

    return "\n\n".join(policy_context)


# ==========================================================
# POLICY EXTRACTION ERROR
# ==========================================================


class PolicyExtractionError(Exception):
    pass


# ==========================================================
# PDF AND TXT POLICY EXTRACTION
# ==========================================================


def extract_policy_text(file_obj):
    """
    Extract readable text from PDF or TXT files.

    Accepts Django UploadedFile or FieldFile.
    """

    try:
        file_obj.seek(0)
        raw_data = file_obj.read()

        if not raw_data:
            raise PolicyExtractionError("The uploaded file is empty.")

        if len(raw_data) > MAX_POLICY_SIZE:
            raise PolicyExtractionError("File size must not exceed 5 MB.")

        extension = Path(file_obj.name).suffix.lower()

        if extension == ".txt":

            try:
                content = raw_data.decode("utf-8-sig")

            except UnicodeDecodeError as exc:
                raise PolicyExtractionError(
                    "TXT file must use UTF-8 encoding."
                ) from exc

        elif extension == ".pdf":

            try:
                reader = PdfReader(BytesIO(raw_data))

                if reader.is_encrypted:
                    raise PolicyExtractionError(
                        "Password-protected PDFs are not supported."
                    )

                content = "\n".join(page.extract_text() or "" for page in reader.pages)

            except PolicyExtractionError:
                raise

            except Exception as exc:
                raise PolicyExtractionError("Unable to read this PDF file.") from exc

        else:
            raise PolicyExtractionError("Only PDF and TXT files are supported.")

        content = content.strip()

        if not content:
            raise PolicyExtractionError("No readable text found in the uploaded file.")

        return content

    except PolicyExtractionError:
        raise

    except Exception as exc:
        raise PolicyExtractionError("Unable to extract policy text.") from exc
