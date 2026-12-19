from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from .models import Employee, Department


class EmployeeCreateForm(forms.Form):
    username = forms.CharField(max_length=150)
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField()
    password = forms.CharField(
        min_length=8,
        widget=forms.PasswordInput,
    )

    employee_id = forms.CharField(max_length=20)
    department = forms.ModelChoiceField(queryset=Department.objects.all())
    designation = forms.CharField(max_length=100)
    phone = forms.CharField(max_length=20, required=False)
    date_of_joining = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    status = forms.ChoiceField(choices=Employee.EmploymentStatus.choices)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()

        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already registered.")

        return username

    def clean_employee_id(self):
        employee_id = self.cleaned_data["employee_id"].strip()

        if Employee.objects.filter(employee_id__iexact=employee_id).exists():
            raise forms.ValidationError("This Employee ID already exists.")

        return employee_id

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("This email address is already registered.")

        return email

    def clean_date_of_joining(self):
        joining_date = self.cleaned_data["date_of_joining"]

        if joining_date > timezone.localdate():
            raise forms.ValidationError("Joining date cannot be in the future.")

        return joining_date


class EmployeeUpdateForm(forms.ModelForm):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField()

    class Meta:
        model = Employee
        fields = [
            "employee_id",
            "department",
            "designation",
            "phone",
            "date_of_joining",
            "status",
        ]

        widgets = {
            "date_of_joining": forms.DateInput(
                attrs={"type": "date"},
                format="%Y-%m-%d",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            self.fields["first_name"].initial = self.instance.user.first_name
            self.fields["last_name"].initial = self.instance.user.last_name
            self.fields["email"].initial = self.instance.user.email

        self.fields["date_of_joining"].input_formats = ["%Y-%m-%d"]

    def clean_employee_id(self):
        employee_id = self.cleaned_data["employee_id"].strip()

        if (
            Employee.objects.filter(employee_id__iexact=employee_id)
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            raise forms.ValidationError("This Employee ID already exists.")

        return employee_id

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        if (
            User.objects.filter(email__iexact=email)
            .exclude(pk=self.instance.user.pk)
            .exists()
        ):
            raise forms.ValidationError("This email address is already registered.")

        return email

    def clean_date_of_joining(self):
        joining_date = self.cleaned_data["date_of_joining"]

        if joining_date > timezone.localdate():
            raise forms.ValidationError("Joining date cannot be in the future.")

        return joining_date
