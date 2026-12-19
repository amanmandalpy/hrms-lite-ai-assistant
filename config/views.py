from django.shortcuts import render
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from employees.models import Employee, Department
from attendance.models import Attendance
from leave_management.models import LeaveRequest
from ai_assistant.models import PolicyDocument
from django.db.models import Q
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect
from django.shortcuts import get_object_or_404


from employees.forms import EmployeeCreateForm, EmployeeUpdateForm


@login_required(login_url="/admin/login/")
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


@login_required(login_url="/admin/login/")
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


@login_required(login_url="/admin/login/")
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


@login_required(login_url="/admin/login/")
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


@login_required(login_url="/admin/login/")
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
