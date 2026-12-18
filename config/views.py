from django.shortcuts import render
from django.utils import timezone

from employees.models import Employee
from attendance.models import Attendance
from leave_management.models import LeaveRequest
from ai_assistant.models import PolicyDocument


def dashboard(request):
    today = timezone.localdate()

    context = {
        "total_employees": Employee.objects.count(),
        "present_today": Attendance.objects.filter(
            date=today,
            status__in=[
                Attendance.AttendanceStatus.PRESENT,
                Attendance.AttendanceStatus.HALF_DAY,
                Attendance.AttendanceStatus.WORK_FROM_HOME,
            ],
        ).count(),
        "pending_leaves": LeaveRequest.objects.filter(
            status=LeaveRequest.LeaveStatus.PENDING
        ).count(),
        "active_policies": PolicyDocument.objects.filter(is_active=True).count(),
    }

    return render(request, "dashboard.html", context)
