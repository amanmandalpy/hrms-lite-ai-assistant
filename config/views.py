from django.shortcuts import render
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from employees.models import Employee, Department
from attendance.models import Attendance
from leave_management.models import LeaveRequest
from leave_management.forms import LeaveRequestForm
from ai_assistant.models import PolicyDocument
from django.db.models import Q
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect
from django.shortcuts import get_object_or_404
from attendance.forms import AttendanceForm


from employees.forms import EmployeeCreateForm, EmployeeUpdateForm


@login_required
def dashboard(request):
    today = timezone.localdate()
    user = request.user

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if is_hr_manager:
        recent_leaves = LeaveRequest.objects.select_related(
            "employee",
            "employee__user",
        ).order_by("-created_at")[:5]
    else:
        recent_leaves = (
            LeaveRequest.objects.select_related(
                "employee",
                "employee__user",
            )
            .filter(employee__user=user)
            .order_by("-created_at")[:5]
        )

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
        "recent_leaves": recent_leaves,
    }

    return render(request, "dashboard.html", context)


@login_required
def employee_list(request):
    user = request.user

    employees = Employee.objects.select_related(
        "user",
        "department",
    )

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if not is_hr_manager:
        employees = employees.filter(user=user)

    search = request.GET.get("search", "").strip()
    department_id = request.GET.get("department", "")
    status = request.GET.get("status", "")

    if search:
        employees = employees.filter(
            Q(employee_id__icontains=search)
            | Q(user__first_name__icontains=search)
            | Q(user__last_name__icontains=search)
            | Q(user__username__icontains=search)
            | Q(designation__icontains=search)
        )

    if department_id:
        employees = employees.filter(department_id=department_id)

    if status:
        employees = employees.filter(status=status)

    context = {
        "employees": employees,
        "departments": Department.objects.all(),
        "search": search,
        "selected_department": department_id,
        "selected_status": status,
        "total_employees": employees.count(),
    }

    return render(request, "employees/list.html", context)


@login_required
def employee_create(request):
    user = request.user

    is_hr_admin = user.is_superuser or user.groups.filter(name="HR Admin").exists()

    if not is_hr_admin:
        raise PermissionDenied("Only HR Admin can create employees.")

    if request.method == "POST":
        form = EmployeeCreateForm(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    new_user = User.objects.create_user(
                        username=form.cleaned_data["username"],
                        first_name=form.cleaned_data["first_name"],
                        last_name=form.cleaned_data["last_name"],
                        email=form.cleaned_data["email"],
                        password=form.cleaned_data["password"],
                    )

                    Employee.objects.create(
                        user=new_user,
                        employee_id=form.cleaned_data["employee_id"],
                        department=form.cleaned_data["department"],
                        designation=form.cleaned_data["designation"],
                        phone=form.cleaned_data["phone"],
                        date_of_joining=form.cleaned_data["date_of_joining"],
                        status=form.cleaned_data["status"],
                    )

                messages.success(request, "Employee created successfully.")
                return redirect("employee_list")

            except Exception:
                messages.error(
                    request, "Employee could not be created. Please try again."
                )
    else:
        form = EmployeeCreateForm()

    return render(
        request,
        "employees/create.html",
        {"form": form},
    )


@login_required
def employee_detail(request, pk):
    user = request.user

    employees = Employee.objects.select_related(
        "user",
        "department",
    )

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if not is_hr_manager:
        employees = employees.filter(user=user)

    employee = get_object_or_404(employees, pk=pk)

    context = {
        "employee": employee,
    }

    return render(
        request,
        "employees/detail.html",
        context,
    )


@login_required
def employee_update(request, pk):
    user = request.user

    is_hr_admin = user.is_superuser or user.groups.filter(name="HR Admin").exists()

    if not is_hr_admin:
        raise PermissionDenied("Only HR Admin can update employees.")

    employee = get_object_or_404(
        Employee.objects.select_related("user", "department"),
        pk=pk,
    )

    if request.method == "POST":
        form = EmployeeUpdateForm(
            request.POST,
            instance=employee,
        )

        if form.is_valid():
            with transaction.atomic():
                updated_employee = form.save()

                updated_employee.user.first_name = form.cleaned_data["first_name"]
                updated_employee.user.last_name = form.cleaned_data["last_name"]
                updated_employee.user.email = form.cleaned_data["email"]

                updated_employee.user.save(
                    update_fields=[
                        "first_name",
                        "last_name",
                        "email",
                    ]
                )

            messages.success(
                request,
                "Employee updated successfully.",
            )

            return redirect(
                "employee_detail",
                pk=employee.pk,
            )

    else:
        form = EmployeeUpdateForm(instance=employee)

    return render(
        request,
        "employees/edit.html",
        {
            "form": form,
            "employee": employee,
        },
    )


@login_required
def attendance_list(request):
    user = request.user
    today = timezone.localdate()

    attendance_records = Attendance.objects.select_related(
        "employee",
        "employee__user",
        "recorded_by",
    )

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if not is_hr_manager:
        attendance_records = attendance_records.filter(employee__user=user)

    search = request.GET.get("search", "").strip()
    selected_date = request.GET.get("date", "").strip()
    selected_status = request.GET.get("status", "").strip()

    if search:
        attendance_records = attendance_records.filter(
            Q(employee__employee_id__icontains=search)
            | Q(employee__user__first_name__icontains=search)
            | Q(employee__user__last_name__icontains=search)
            | Q(employee__user__username__icontains=search)
        )

    if selected_date:
        attendance_records = attendance_records.filter(date=selected_date)

    if selected_status:
        attendance_records = attendance_records.filter(status=selected_status)

        today = timezone.localdate()

    today_records = Attendance.objects.filter(date=today)

    if not is_hr_manager:
        today_records = today_records.filter(employee__user=user)

    present_today = today_records.filter(
        status=Attendance.AttendanceStatus.PRESENT
    ).count()

    absent_today = today_records.filter(
        status=Attendance.AttendanceStatus.ABSENT
    ).count()

    half_day_today = today_records.filter(
        status=Attendance.AttendanceStatus.HALF_DAY
    ).count()

    work_from_home_today = today_records.filter(
        status=Attendance.AttendanceStatus.WORK_FROM_HOME
    ).count()

    context = {
        "attendance_records": attendance_records,
        "search": search,
        "selected_date": selected_date,
        "selected_status": selected_status,
        "total_records": attendance_records.count(),
        "is_hr_manager": is_hr_manager,
        "present_today": present_today,
        "absent_today": absent_today,
        "half_day_today": half_day_today,
        "work_from_home_today": work_from_home_today,
    }

    return render(
        request,
        "attendance/list.html",
        context,
    )


@login_required
def attendance_create(request):
    user = request.user

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if not is_hr_manager:
        raise PermissionDenied

    if request.method == "POST":
        form = AttendanceForm(request.POST)

        if form.is_valid():
            attendance = form.save(commit=False)
            attendance.recorded_by = user

            try:
                attendance.save()
                messages.success(request, "Attendance marked successfully.")
                return redirect("attendance_list")

            except Exception:
                form.add_error(
                    None, "Attendance for this employee and date may already exist."
                )
    else:
        form = AttendanceForm()

    return render(
        request,
        "attendance/create.html",
        {"form": form},
    )


@login_required
def attendance_update(request, pk):
    user = request.user

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if not is_hr_manager:
        raise PermissionDenied

    attendance = get_object_or_404(
        Attendance.objects.select_related("employee", "employee__user"),
        pk=pk,
    )

    if request.method == "POST":
        form = AttendanceForm(request.POST, instance=attendance)

        if form.is_valid():
            try:
                form.save()
                messages.success(request, "Attendance updated successfully.")
                return redirect("attendance_list")

            except Exception:
                form.add_error(
                    None,
                    "Unable to update attendance. Please check the submitted data.",
                )
    else:
        form = AttendanceForm(instance=attendance)

    return render(
        request,
        "attendance/edit.html",
        {
            "form": form,
            "attendance": attendance,
        },
    )


@login_required
def attendance_delete(request, pk):
    user = request.user

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if not is_hr_manager:
        raise PermissionDenied

    attendance = get_object_or_404(Attendance, pk=pk)

    if request.method == "POST":
        attendance.delete()

        messages.success(request, "Attendance record deleted successfully.")
        return redirect("attendance_list")

    return render(
        request,
        "attendance/delete.html",
        {"attendance": attendance},
    )


@login_required
def leave_list(request):
    user = request.user

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    leave_requests = LeaveRequest.objects.select_related(
        "employee",
        "employee__user",
        "reviewed_by",
    )

    if not is_hr_manager:
        leave_requests = leave_requests.filter(employee__user=user)

    search = request.GET.get("search", "").strip()
    selected_status = request.GET.get("status", "").strip()
    selected_leave_type = request.GET.get("leave_type", "").strip()

    if search:
        leave_requests = leave_requests.filter(
            Q(employee__employee_id__icontains=search)
            | Q(employee__user__first_name__icontains=search)
            | Q(employee__user__last_name__icontains=search)
            | Q(employee__user__username__icontains=search)
        )

    if selected_status:
        leave_requests = leave_requests.filter(status=selected_status)

    if selected_leave_type:
        leave_requests = leave_requests.filter(leave_type=selected_leave_type)

    context = {
        "leave_requests": leave_requests,
        "is_hr_manager": is_hr_manager,
        "search": search,
        "selected_status": selected_status,
        "selected_leave_type": selected_leave_type,
        "total_leaves": leave_requests.count(),
        "pending_leaves": leave_requests.filter(
            status=LeaveRequest.LeaveStatus.PENDING
        ).count(),
        "approved_leaves": leave_requests.filter(
            status=LeaveRequest.LeaveStatus.APPROVED
        ).count(),
        "rejected_leaves": leave_requests.filter(
            status=LeaveRequest.LeaveStatus.REJECTED
        ).count(),
        "leave_status_choices": LeaveRequest.LeaveStatus.choices,
        "leave_type_choices": LeaveRequest.LeaveType.choices,
    }

    return render(request, "leaves/list.html", context)


@login_required
def leave_create(request):
    employee = Employee.objects.filter(user=request.user).first()

    if employee is None:
        raise PermissionDenied("No employee profile found.")

    if request.method == "POST":
        form = LeaveRequestForm(request.POST)

        if form.is_valid():
            leave_request = form.save(commit=False)
            leave_request.employee = employee
            leave_request.status = LeaveRequest.LeaveStatus.PENDING
            leave_request.save()

            messages.success(request, "Leave request submitted successfully.")

            return redirect("leave_list")
    else:
        form = LeaveRequestForm()

    return render(
        request,
        "leaves/create.html",
        {"form": form},
    )


from django.views.decorators.http import require_POST


@login_required
@require_POST
def leave_review(request, pk):
    user = request.user

    is_hr_manager = (
        user.is_superuser
        or user.groups.filter(name__in=["HR Admin", "Manager"]).exists()
    )

    if not is_hr_manager:
        raise PermissionDenied("You do not have permission to review leave requests.")

    leave_request = get_object_or_404(LeaveRequest, pk=pk)

    if leave_request.status != LeaveRequest.LeaveStatus.PENDING:
        messages.error(request, "Only pending leave requests can be reviewed.")
        return redirect("leave_list")

    action = request.POST.get("action")
    review_comment = request.POST.get("review_comment", "").strip()

    if action == "approve":
        leave_request.status = LeaveRequest.LeaveStatus.APPROVED

    elif action == "reject":
        leave_request.status = LeaveRequest.LeaveStatus.REJECTED

    else:
        messages.error(request, "Invalid review action.")
        return redirect("leave_list")

    leave_request.reviewed_by = user
    leave_request.reviewed_at = timezone.now()
    leave_request.review_comment = review_comment

    leave_request.save(
        update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "review_comment",
            "updated_at",
        ]
    )

    messages.success(request, f"Leave request {action}d successfully.")

    return redirect("leave_list")
