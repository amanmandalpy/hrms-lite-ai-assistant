from django.contrib import admin

from .models import (
    ChatSession,
    ChatMessage,
    PolicyDocument,
    PolicyCategory,
    PolicyVersion,
    PolicyAcknowledgement,
)

# ==========================================================
# CHAT ADMIN
# ==========================================================


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ["created_at"]
    can_delete = False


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

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# ==========================================================
# POLICY CATEGORY ADMIN
# ==========================================================


@admin.register(PolicyCategory)
class PolicyCategoryAdmin(admin.ModelAdmin):

    list_display = [
        "name",
        "created_at",
    ]

    search_fields = ["name"]
    ordering = ["name"]


# ==========================================================
# POLICY VERSION INLINE
# ==========================================================


class PolicyVersionInline(admin.TabularInline):

    model = PolicyVersion
    extra = 0
    can_delete = False

    fields = [
        "version_number",
        "status",
        "effective_date",
        "expiry_date",
        "created_by",
        "created_at",
    ]

    readonly_fields = [
        "version_number",
        "status",
        "effective_date",
        "expiry_date",
        "created_by",
        "created_at",
    ]

    def has_add_permission(self, request, obj=None):
        return False


# ==========================================================
# POLICY DOCUMENT ADMIN
# ==========================================================


@admin.register(PolicyDocument)
class PolicyDocumentAdmin(admin.ModelAdmin):

    list_display = [
        "title",
        "category",
        "status",
        "is_active",
        "effective_date",
        "expiry_date",
        "uploaded_by",
        "uploaded_at",
    ]

    list_filter = [
        "status",
        "category",
        "is_active",
        "uploaded_at",
    ]

    search_fields = [
        "title",
        "category__name",
    ]

    readonly_fields = [
        "file",
        "extracted_text",
        "uploaded_by",
        "uploaded_at",
        "status",
        "is_active",
    ]

    inlines = [PolicyVersionInline]

    def has_delete_permission(self, request, obj=None):
        return False


# ==========================================================
# POLICY VERSION ADMIN
# ==========================================================


@admin.register(PolicyVersion)
class PolicyVersionAdmin(admin.ModelAdmin):

    list_display = [
        "policy",
        "version_number",
        "status",
        "effective_date",
        "expiry_date",
        "created_by",
        "created_at",
    ]

    list_filter = [
        "status",
        "effective_date",
        "expiry_date",
        "created_at",
    ]

    search_fields = [
        "policy__title",
        "extracted_text",
    ]

    readonly_fields = [
        "policy",
        "version_number",
        "file",
        "extracted_text",
        "status",
        "effective_date",
        "expiry_date",
        "created_by",
        "created_at",
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ==========================================================
# POLICY ACKNOWLEDGEMENT ADMIN
# ==========================================================


@admin.register(PolicyAcknowledgement)
class PolicyAcknowledgementAdmin(admin.ModelAdmin):

    list_display = [
        "employee",
        "policy_version",
        "get_policy_title",
        "get_version_number",
        "acknowledged_at",
    ]

    list_filter = [
        "acknowledged_at",
        "policy_version__status",
    ]

    search_fields = [
        "employee__employee_id",
        "employee__user__username",
        "policy_version__policy__title",
    ]

    readonly_fields = [
        "employee",
        "policy_version",
        "acknowledged_at",
    ]

    def get_policy_title(self, obj):
        return obj.policy_version.policy.title

    get_policy_title.short_description = "Policy"

    def get_version_number(self, obj):
        return obj.policy_version.version_number

    get_version_number.short_description = "Version"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
