from pathlib import Path

from rest_framework import serializers

from .models import (
    ChatSession,
    ChatMessage,
    PolicyDocument,
    PolicyVersion,
    PolicyAcknowledgement,
)

# ==========================================================
# CHAT SESSION SERIALIZER
# ==========================================================


class ChatSessionSerializer(serializers.ModelSerializer):

    class Meta:
        model = ChatSession
        fields = [
            "id",
            "title",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]


# ==========================================================
# CHAT MESSAGE SERIALIZER
# ==========================================================


class ChatMessageSerializer(serializers.ModelSerializer):

    class Meta:
        model = ChatMessage
        fields = [
            "id",
            "role",
            "content",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "role",
            "created_at",
        ]

    def validate_content(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError("Message cannot be empty.")

        return value


# ==========================================================
# POLICY DOCUMENT SERIALIZER
# ==========================================================


class PolicyDocumentSerializer(serializers.ModelSerializer):

    class Meta:
        model = PolicyDocument

        fields = [
            "id",
            "title",
            "category",
            "file",
            "extracted_text",
            "status",
            "is_active",
            "effective_date",
            "expiry_date",
            "uploaded_by",
            "uploaded_at",
        ]

        read_only_fields = [
            "id",
            "extracted_text",
            "status",
            "is_active",
            "uploaded_by",
            "uploaded_at",
        ]

    def validate_file(self, value):

        if not value:
            if self.partial and self.instance:
                return self.instance.file

            raise serializers.ValidationError("Policy file is required.")

        extension = Path(value.name).suffix.lower()

        if extension not in [".pdf", ".txt"]:
            raise serializers.ValidationError("Only PDF and TXT files are allowed.")

        if value.size == 0:
            raise serializers.ValidationError("Uploaded file cannot be empty.")

        if value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Maximum file size is 5 MB.")

        return value

    def validate_title(self, value):

        value = value.strip()

        if not value:
            raise serializers.ValidationError("Policy title cannot be empty.")

        return value

    def validate(self, attrs):

        effective_date = attrs.get(
            "effective_date",
            getattr(self.instance, "effective_date", None),
        )

        expiry_date = attrs.get(
            "expiry_date",
            getattr(self.instance, "expiry_date", None),
        )

        if effective_date and expiry_date and expiry_date < effective_date:
            raise serializers.ValidationError(
                {"expiry_date": ("Expiry date cannot be earlier than effective date.")}
            )

        return attrs


# ==========================================================
# POLICY VERSION SERIALIZER
# ==========================================================


class PolicyVersionSerializer(serializers.ModelSerializer):

    policy = serializers.PrimaryKeyRelatedField(read_only=True)

    policy_title = serializers.CharField(
        source="policy.title",
        read_only=True,
    )

    created_by_name = serializers.CharField(
        source="created_by.username",
        read_only=True,
    )

    class Meta:
        model = PolicyVersion

        fields = [
            "id",
            "policy",
            "policy_title",
            "version_number",
            "file",
            "extracted_text",
            "status",
            "effective_date",
            "expiry_date",
            "created_by",
            "created_by_name",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "version_number",
            "extracted_text",
            "status",
            "created_by",
            "created_by_name",
            "created_at",
        ]

    def validate_file(self, value):

        if not value:
            raise serializers.ValidationError("Policy version file is required.")

        extension = Path(value.name).suffix.lower()

        if extension not in [".pdf", ".txt"]:
            raise serializers.ValidationError("Only PDF and TXT files are allowed.")

        if value.size == 0:
            raise serializers.ValidationError("Uploaded file cannot be empty.")

        if value.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Maximum file size is 5 MB.")

        return value

    def validate(self, attrs):

        effective_date = attrs.get("effective_date")
        expiry_date = attrs.get("expiry_date")

        if effective_date and expiry_date and expiry_date < effective_date:
            raise serializers.ValidationError(
                {"expiry_date": ("Expiry date cannot be earlier than effective date.")}
            )

        return attrs


# ==========================================================
# POLICY ACKNOWLEDGEMENT SERIALIZER
# ==========================================================


class PolicyAcknowledgementSerializer(serializers.ModelSerializer):

    employee_id = serializers.CharField(
        source="employee.employee_id",
        read_only=True,
    )

    employee_name = serializers.CharField(
        source="employee.user.username",
        read_only=True,
    )

    policy_title = serializers.CharField(
        source="policy_version.policy.title",
        read_only=True,
    )

    version_number = serializers.IntegerField(
        source="policy_version.version_number",
        read_only=True,
    )

    class Meta:
        model = PolicyAcknowledgement

        fields = [
            "id",
            "employee",
            "employee_id",
            "employee_name",
            "policy_version",
            "policy_title",
            "version_number",
            "acknowledged_at",
        ]

        read_only_fields = [
            "id",
            "employee",
            "employee_id",
            "employee_name",
            "policy_version",
            "policy_title",
            "version_number",
            "acknowledged_at",
        ]
