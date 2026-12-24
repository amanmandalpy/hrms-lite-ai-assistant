from django.contrib import admin

from .models import ChatSession, ChatMessage, PolicyDocument, PolicyCategory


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
        "title",
        "category",
        "is_active",
        "uploaded_by",
        "uploaded_at",
    ]

    list_filter = [
        "category",
        "is_active",
        "uploaded_at",
    ]

    search_fields = ["title"]

    readonly_fields = [
        "uploaded_by",
        "uploaded_at",
    ]


@admin.register(PolicyCategory)
class PolicyCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "created_at"]
    search_fields = ["name"]
    ordering = ["name"]
