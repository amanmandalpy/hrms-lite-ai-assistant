from pathlib import Path

from rest_framework import serializers

from .models import ChatSession, ChatMessage, PolicyDocument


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


class PolicyDocumentSerializer(serializers.ModelSerializer):

    class Meta:
        model = PolicyDocument
        fields = [
            "id",
            "title",
            "category",
            "file",
            "is_active",
            "uploaded_by",
            "uploaded_at",
        ]
        read_only_fields = [
            "id",
            "uploaded_by",
            "uploaded_at",
        ]

    def validate_file(self, value):

        # Allow empty file field during partial updates
        if not value:
            if self.partial:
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
