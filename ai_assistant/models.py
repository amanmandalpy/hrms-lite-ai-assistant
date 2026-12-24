from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

# ==========================================================
# CHAT SESSION MODEL
# ==========================================================


class ChatSession(models.Model):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ai_chat_sessions",
    )

    title = models.CharField(max_length=200, default="New Chat")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.user.username} - {self.title}"


# ==========================================================
# CHAT MESSAGE MODEL
# ==========================================================


class ChatMessage(models.Model):

    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
    )

    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.role} - {self.session.title}"


# ==========================================================
# POLICY CATEGORY MODEL
# ==========================================================


class PolicyCategory(models.Model):

    name = models.CharField(
        max_length=100,
        unique=True,
    )

    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Policy Categories"

    def __str__(self):
        return self.name


# ==========================================================
# POLICY DOCUMENT MODEL
# ==========================================================


class PolicyDocument(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCHEDULED = "scheduled", "Scheduled"
        ACTIVE = "active", "Active"
        EXPIRED = "expired", "Expired"
        INACTIVE = "inactive", "Inactive"

    title = models.CharField(max_length=200)

    category = models.ForeignKey(
        PolicyCategory,
        on_delete=models.PROTECT,
        related_name="policies",
        null=True,
        blank=True,
    )

    # Legacy fields retained for backward compatibility.
    file = models.FileField(
        upload_to="hr_policies/",
    )

    extracted_text = models.TextField(blank=True)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_hr_policies",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    # Backward compatibility with existing API consumers.
    is_active = models.BooleanField(default=False)

    effective_date = models.DateField(
        null=True,
        blank=True,
    )

    expiry_date = models.DateField(
        null=True,
        blank=True,
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def clean(self):

        if (
            self.effective_date
            and self.expiry_date
            and self.expiry_date < self.effective_date
        ):
            raise ValidationError(
                {"expiry_date": ("Expiry date cannot be earlier than effective date.")}
            )

    def __str__(self):
        return self.title


# ==========================================================
# POLICY VERSION MODEL
# ==========================================================


class PolicyVersion(models.Model):

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCHEDULED = "scheduled", "Scheduled"
        ACTIVE = "active", "Active"
        EXPIRED = "expired", "Expired"
        INACTIVE = "inactive", "Inactive"

    policy = models.ForeignKey(
        PolicyDocument,
        on_delete=models.CASCADE,
        related_name="versions",
    )

    version_number = models.PositiveIntegerField()

    file = models.FileField(
        upload_to="hr_policies/versions/",
    )

    extracted_text = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    effective_date = models.DateField(
        null=True,
        blank=True,
    )

    expiry_date = models.DateField(
        null=True,
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_policy_versions",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version_number"]

        constraints = [
            # Every version number must be unique per policy.
            models.UniqueConstraint(
                fields=["policy", "version_number"],
                name="unique_policy_version_number",
            ),
            # Only one Active version per policy.
            models.UniqueConstraint(
                fields=["policy"],
                condition=Q(status="active"),
                name="unique_active_policy_version",
            ),
            # Only one Scheduled version per policy.
            models.UniqueConstraint(
                fields=["policy"],
                condition=Q(status="scheduled"),
                name="unique_scheduled_policy_version",
            ),
        ]

    def clean(self):

        if (
            self.effective_date
            and self.expiry_date
            and self.expiry_date < self.effective_date
        ):
            raise ValidationError(
                {"expiry_date": ("Expiry date cannot be earlier than effective date.")}
            )

    def save(self, *args, **kwargs):

        if self.pk:

            original = PolicyVersion.objects.get(pk=self.pk)

            immutable_fields = [
                "policy_id",
                "version_number",
                "file",
                "extracted_text",
                "effective_date",
                "expiry_date",
                "created_by_id",
            ]

            for field in immutable_fields:

                if getattr(self, field) != getattr(original, field):
                    raise ValidationError(
                        f"Policy version field '{field}' cannot be changed."
                    )

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.policy.title} - v{self.version_number}"


# ==========================================================
# POLICY ACKNOWLEDGEMENT MODEL
# ==========================================================


class PolicyAcknowledgement(models.Model):

    employee = models.ForeignKey(
        "employees.Employee",
        on_delete=models.CASCADE,
        related_name="policy_acknowledgements",
    )

    policy_version = models.ForeignKey(
        PolicyVersion,
        on_delete=models.PROTECT,
        related_name="acknowledgements",
    )

    acknowledged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-acknowledged_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["employee", "policy_version"],
                name="unique_employee_policy_acknowledgement",
            )
        ]

    def __str__(self):

        return (
            f"{self.employee.employee_id} - "
            f"{self.policy_version.policy.title} "
            f"(v{self.policy_version.version_number})"
        )
