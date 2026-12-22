from django.contrib import admin
from .models import LeaveRequest

# Register your models here.


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = (
        "employee",
        "leave_type",
        "start_date",
        "end_date",
        "status",
        "reviewed_by",
        "created_at",
    )

    list_filter = ("status", "leave_type", "start_date")
    search_fields = (
        "employee__employee_id",
        "employee__user__username",
        "employee__user__first_name",
        "employee__user__last_name",
    )
    readonly_fields = ("created_at", "updated_at")
