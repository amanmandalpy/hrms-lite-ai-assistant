from django.contrib import admin

from .models import ChatSession, ChatMessage
from .models import ChatSession, ChatMessage, PolicyDocument


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ["created_at"]


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "user",
        "title",
        "created_at",
        "updated_at",
    ]

    list_filter = ["created_at", "updated_at"]

    search_fields = [
        "user__username",
        "title",
    ]

    readonly_fields = [
        "created_at",
        "updated_at",
    ]

    inlines = [ChatMessageInline]


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "session",
        "role",
        "created_at",
    ]

    list_filter = ["role", "created_at"]

    search_fields = [
        "content",
        "session__title",
        "session__user__username",
    ]

    readonly_fields = ["created_at"]


@admin.register(PolicyDocument)
class PolicyDocumentAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "title",
        "uploaded_by",
        "is_active",
        "uploaded_at",
    ]

    list_filter = ["is_active", "uploaded_at"]

    search_fields = ["title"]

    readonly_fields = ["extracted_text", "uploaded_at"]
