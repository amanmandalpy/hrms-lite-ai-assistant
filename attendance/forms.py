from django import forms
from django.utils import timezone

from employees.models import Employee
from .models import Attendance


class AttendanceForm(forms.ModelForm):
    class Meta:
        model = Attendance
        fields = [
            "employee",
            "date",
            "status",
            "check_in",
            "check_out",
            "notes",
        ]

        widgets = {
            "date": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),
            "check_in": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "check_out": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "notes": forms.Textarea(attrs={"rows": 3, "placeholder": "Optional notes"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["date"].input_formats = ["%Y-%m-%d"]
        self.fields["check_in"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["check_out"].input_formats = ["%Y-%m-%dT%H:%M"]

        self.fields["employee"].queryset = Employee.objects.filter(
            status=Employee.EmploymentStatus.ACTIVE
        ).select_related("user")

    def clean(self):
        cleaned_data = super().clean()

        date = cleaned_data.get("date")
        check_in = cleaned_data.get("check_in")
        check_out = cleaned_data.get("check_out")

        if date and date > timezone.localdate():
            self.add_error("date", "Attendance date cannot be in the future.")

        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", "Check-out must be after check-in.")

        return cleaned_data
