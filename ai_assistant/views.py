from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import (
    PermissionDenied,
    ValidationError,
)
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsHRAdmin
from employees.models import Employee

from .models import (
    ChatSession,
    ChatMessage,
    PolicyDocument,
    PolicyVersion,
    PolicyAcknowledgement,
)

from .serializers import (
    ChatSessionSerializer,
    ChatMessageSerializer,
    PolicyDocumentSerializer,
    PolicyVersionSerializer,
    PolicyAcknowledgementSerializer,
)

from .services.policy_service import (
    extract_policy_text,
    get_active_policy_context,
    refresh_policy_lifecycle,
    PolicyExtractionError,
)

from .services.llm_service import (
    GeminiService,
    GeminiServiceError,
)

# ==========================================================
# HELPER
# ==========================================================


def is_hr_admin(user):
    return user.is_superuser or user.groups.filter(name="HR Admin").exists()


# ==========================================================
# CHAT SESSION VIEWSET
# ==========================================================


class ChatSessionViewSet(viewsets.ModelViewSet):

    serializer_class = ChatSessionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return ChatSession.objects.filter(user=self.request.user).order_by(
            "-updated_at"
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="messages",
    )
    def messages(self, request, pk=None):

        session = self.get_object()

        if request.method == "GET":
            messages = session.messages.all()

            serializer = ChatMessageSerializer(
                messages,
                many=True,
            )

            return Response(serializer.data)

        serializer = ChatMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user_message = serializer.save(
            session=session,
            role=ChatMessage.Role.USER,
        )

        previous_messages = list(
            session.messages.exclude(id=user_message.id).order_by("-created_at")[:10]
        )

        previous_messages.reverse()

        conversation_history = []

        for message in previous_messages:
            role = "USER" if message.role == ChatMessage.Role.USER else "ASSISTANT"

            conversation_history.append(f"{role}: {message.content}")

        history_text = "\n".join(conversation_history)

        prompt = f"""
You are a professional HRMS AI Assistant.

Instructions:
1. Answer in clear and simple English.
2. Be helpful, professional, and accurate.
3. Use conversation history to understand the question.
4. Do not invent company-specific HR policies,
   leave balances, employee details, or salary information.
5. If company-specific information is unavailable,
   clearly explain that it is not available.
6. Do not claim that you accessed company records
   or databases.

Previous conversation:
{history_text}

Current user question:
{user_message.content}

Provide a clear and relevant answer.
"""

        try:
            gemini_service = GeminiService()

            policy_context = get_active_policy_context()

            answer = gemini_service.generate_response(
                prompt,
                policy_context=policy_context,
            )

        except GeminiServiceError:
            return Response(
                {
                    "error": "AI service is temporarily unavailable.",
                    "user_message": ChatMessageSerializer(user_message).data,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        assistant_message = ChatMessage.objects.create(
            session=session,
            role=ChatMessage.Role.ASSISTANT,
            content=answer,
        )

        session.updated_at = timezone.now()
        session.save(update_fields=["updated_at"])

        return Response(
            {
                "user_message": ChatMessageSerializer(user_message).data,
                "assistant_message": ChatMessageSerializer(assistant_message).data,
            },
            status=status.HTTP_201_CREATED,
        )


# ==========================================================
# POLICY DOCUMENT VIEWSET
# ==========================================================


class PolicyDocumentViewSet(viewsets.ModelViewSet):

    serializer_class = PolicyDocumentSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_permissions(self):

        hr_admin_actions = [
            "create",
            "update",
            "partial_update",
            "destroy",
            "create_version",
            "publish",
            "deactivate",
            "report",
        ]

        if self.action in hr_admin_actions:
            return [
                IsAuthenticated(),
                IsHRAdmin(),
            ]

        return [IsAuthenticated()]

    def get_queryset(self):

        refresh_policy_lifecycle()

        queryset = PolicyDocument.objects.select_related(
            "category",
            "uploaded_by",
        )

        if not is_hr_admin(self.request.user):
            queryset = queryset.filter(
                status=PolicyDocument.Status.ACTIVE,
                is_active=True,
            )

        params = self.request.query_params

        search = params.get("search")

        if search:
            queryset = queryset.filter(title__icontains=search.strip())

        category = params.get("category")

        if category:
            queryset = queryset.filter(category_id=category)

        policy_status = params.get("status")

        if policy_status:

            if policy_status not in PolicyDocument.Status.values:
                raise ValidationError({"status": "Invalid policy status."})

            queryset = queryset.filter(status=policy_status)

        effective_from = params.get("effective_from")
        effective_to = params.get("effective_to")

        if effective_from:

            parsed_date = parse_date(effective_from)

            if not parsed_date:
                raise ValidationError({"effective_from": "Use YYYY-MM-DD format."})

            queryset = queryset.filter(effective_date__gte=parsed_date)

        if effective_to:

            parsed_date = parse_date(effective_to)

            if not parsed_date:
                raise ValidationError({"effective_to": "Use YYYY-MM-DD format."})

            queryset = queryset.filter(effective_date__lte=parsed_date)

        return queryset.order_by("-uploaded_at")

    # ------------------------------------------------------
    # PREVENT POLICY DELETION
    # ------------------------------------------------------

    def destroy(self, request, *args, **kwargs):

        return Response(
            {
                "error": (
                    "Policy deletion is disabled to preserve "
                    "version and acknowledgement history. "
                    "Use deactivate instead."
                )
            },
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    # ------------------------------------------------------
    # CREATE POLICY
    # ------------------------------------------------------

    def perform_create(self, serializer):

        uploaded_file = serializer.validated_data["file"]

        try:
            extracted_text = extract_policy_text(uploaded_file)

        except PolicyExtractionError as exc:
            raise ValidationError({"file": str(exc)})

        with transaction.atomic():

            policy = serializer.save(
                uploaded_by=self.request.user,
                extracted_text=extracted_text,
                status=PolicyDocument.Status.DRAFT,
                is_active=False,
            )

            PolicyVersion.objects.create(
                policy=policy,
                version_number=1,
                file=policy.file.name,
                extracted_text=extracted_text,
                effective_date=policy.effective_date,
                expiry_date=policy.expiry_date,
                created_by=self.request.user,
                status=PolicyVersion.Status.DRAFT,
            )

    # ------------------------------------------------------
    # UPDATE POLICY METADATA
    # ------------------------------------------------------

    def perform_update(self, serializer):

        if "file" in serializer.validated_data:
            raise ValidationError(
                {
                    "file": (
                        "Policy files cannot be replaced directly. "
                        "Use the create-version endpoint."
                    )
                }
            )

        if (
            "effective_date" in serializer.validated_data
            or "expiry_date" in serializer.validated_data
        ):
            raise ValidationError(
                {
                    "dates": (
                        "Version dates cannot be changed directly. "
                        "Create a new policy version instead."
                    )
                }
            )

        serializer.save()

    # ------------------------------------------------------
    # CREATE NEW POLICY VERSION
    # POST /api/ai/policies/{id}/create-version/
    # ------------------------------------------------------

    @action(
        detail=True,
        methods=["post"],
        url_path="create-version",
        parser_classes=[MultiPartParser, FormParser],
    )
    def create_version(self, request, pk=None):

        policy = self.get_object()

        if policy.status == PolicyDocument.Status.INACTIVE:
            raise ValidationError("Cannot create a version for an inactive policy.")

        uploaded_file = request.FILES.get("file")

        if not uploaded_file:
            raise ValidationError({"file": "A policy version file is required."})

        try:
            extracted_text = extract_policy_text(uploaded_file)

        except PolicyExtractionError as exc:
            raise ValidationError({"file": str(exc)})

        effective_date_raw = request.data.get("effective_date")
        expiry_date_raw = request.data.get("expiry_date")

        effective_date = None
        expiry_date = None

        if effective_date_raw:
            effective_date = parse_date(str(effective_date_raw))

            if not effective_date:
                raise ValidationError({"effective_date": "Use YYYY-MM-DD format."})

        if expiry_date_raw:
            expiry_date = parse_date(str(expiry_date_raw))

            if not expiry_date:
                raise ValidationError({"expiry_date": "Use YYYY-MM-DD format."})

        with transaction.atomic():

            locked_policy = PolicyDocument.objects.select_for_update().get(pk=policy.pk)

            if locked_policy.status == PolicyDocument.Status.INACTIVE:
                raise ValidationError("Cannot create a version for an inactive policy.")

            latest_version = (
                PolicyVersion.objects.filter(policy=locked_policy)
                .order_by("-version_number")
                .first()
            )

            next_version_number = (
                latest_version.version_number + 1 if latest_version else 1
            )

            # Inherit existing policy dates when omitted.
            if not effective_date_raw:
                effective_date = locked_policy.effective_date

            if not expiry_date_raw:
                expiry_date = locked_policy.expiry_date

            if effective_date and expiry_date and expiry_date < effective_date:
                raise ValidationError(
                    {
                        "expiry_date": (
                            "Expiry date cannot be earlier " "than effective date."
                        )
                    }
                )

            version = PolicyVersion.objects.create(
                policy=locked_policy,
                version_number=next_version_number,
                file=uploaded_file,
                extracted_text=extracted_text,
                effective_date=effective_date,
                expiry_date=expiry_date,
                created_by=request.user,
                status=PolicyVersion.Status.DRAFT,
            )

        return Response(
            PolicyVersionSerializer(version).data,
            status=status.HTTP_201_CREATED,
        )

    # ------------------------------------------------------
    # PUBLISH POLICY VERSION
    # POST /api/ai/policies/{id}/publish/
    # ------------------------------------------------------

    @action(
        detail=True,
        methods=["post"],
        url_path="publish",
    )
    def publish(self, request, pk=None):

        policy = self.get_object()
        version_id = request.data.get("version_id")

        if not version_id:
            raise ValidationError({"version_id": "Version ID is required."})

        today = timezone.localdate()

        with transaction.atomic():
            locked_policy = PolicyDocument.objects.select_for_update().get(pk=policy.pk)

            try:
                version = PolicyVersion.objects.select_for_update().get(
                    pk=version_id,
                    policy=locked_policy,
                )
            except PolicyVersion.DoesNotExist:
                raise ValidationError(
                    {"version_id": "Version does not belong to this policy."}
                )

            if version.status == PolicyVersion.Status.INACTIVE:
                raise ValidationError("An inactive version cannot be published again.")

            if version.status == PolicyVersion.Status.EXPIRED:
                raise ValidationError("An expired version cannot be published.")

            if version.expiry_date and version.expiry_date < today:
                raise ValidationError(
                    {"expiry_date": "This version has already expired."}
                )

            if (
                version.effective_date
                and version.expiry_date
                and version.expiry_date < version.effective_date
            ):
                raise ValidationError(
                    {"expiry_date": "Expiry date cannot precede effective date."}
                )

            if version.effective_date and version.effective_date > today:
                # Keep the existing Active version until the new version is effective.
                PolicyVersion.objects.filter(
                    policy=locked_policy,
                    status=PolicyVersion.Status.SCHEDULED,
                ).exclude(pk=version.pk).update(status=PolicyVersion.Status.INACTIVE)

                new_status = PolicyVersion.Status.SCHEDULED

            else:
                # Immediate publication: expire old Active and remove old Scheduled.
                PolicyVersion.objects.filter(
                    policy=locked_policy,
                    status=PolicyVersion.Status.ACTIVE,
                ).exclude(pk=version.pk).update(status=PolicyVersion.Status.EXPIRED)

                PolicyVersion.objects.filter(
                    policy=locked_policy,
                    status=PolicyVersion.Status.SCHEDULED,
                ).exclude(pk=version.pk).update(status=PolicyVersion.Status.INACTIVE)

                new_status = PolicyVersion.Status.ACTIVE

            version.status = new_status
            version.save(update_fields=["status"])

            if new_status == PolicyVersion.Status.ACTIVE:
                locked_policy.status = PolicyDocument.Status.ACTIVE
                locked_policy.is_active = True
                locked_policy.effective_date = version.effective_date
                locked_policy.expiry_date = version.expiry_date
            else:
                # Existing Active policy remains the current policy.
                active_version = PolicyVersion.objects.filter(
                    policy=locked_policy,
                    status=PolicyVersion.Status.ACTIVE,
                ).first()

                if active_version:
                    locked_policy.status = PolicyDocument.Status.ACTIVE
                    locked_policy.is_active = True
                    locked_policy.effective_date = active_version.effective_date
                    locked_policy.expiry_date = active_version.expiry_date
                else:
                    locked_policy.status = PolicyDocument.Status.SCHEDULED
                    locked_policy.is_active = False
                    locked_policy.effective_date = version.effective_date
                    locked_policy.expiry_date = version.expiry_date

            locked_policy.save(
                update_fields=[
                    "status",
                    "is_active",
                    "effective_date",
                    "expiry_date",
                ]
            )

        version.refresh_from_db()

        return Response(
            {
                "message": "Policy version published successfully.",
                "policy": locked_policy.title,
                "version": PolicyVersionSerializer(version).data,
            }
        )

    # ------------------------------------------------------
    # DEACTIVATE POLICY
    # POST /api/ai/policies/{id}/deactivate/
    # ------------------------------------------------------

    @action(
        detail=True,
        methods=["post"],
        url_path="deactivate",
    )
    def deactivate(self, request, pk=None):

        with transaction.atomic():

            locked_policy = PolicyDocument.objects.select_for_update().get(pk=pk)

            # Deactivate every version, regardless of its
            # previous lifecycle status.
            PolicyVersion.objects.filter(
                policy=locked_policy,
            ).update(status=PolicyVersion.Status.INACTIVE)

            locked_policy.status = PolicyDocument.Status.INACTIVE
            locked_policy.is_active = False

            locked_policy.save(update_fields=["status", "is_active"])

        return Response(
            {
                "message": "Policy and all its versions deactivated successfully.",
                "acknowledgement_history_preserved": True,
            }
        )

    # ------------------------------------------------------
    # POLICY VERSION HISTORY
    # GET /api/ai/policies/{id}/versions/
    # ------------------------------------------------------

    @action(
        detail=True,
        methods=["get"],
        url_path="versions",
    )
    def versions(self, request, pk=None):

        policy = self.get_object()

        queryset = policy.versions.select_related("created_by").order_by(
            "-version_number"
        )

        if not is_hr_admin(request.user):
            queryset = queryset.filter(status=PolicyVersion.Status.ACTIVE)

        serializer = PolicyVersionSerializer(
            queryset,
            many=True,
        )

        return Response(serializer.data)

    # ------------------------------------------------------
    # EMPLOYEE ACKNOWLEDGEMENT
    # POST /api/ai/policies/{id}/acknowledge/
    # ------------------------------------------------------

    @action(
        detail=True,
        methods=["post"],
        url_path="acknowledge",
    )
    def acknowledge(self, request, pk=None):

        refresh_policy_lifecycle()

        policy = self.get_object()

        version_id = request.data.get("version_id")

        if not version_id:
            raise ValidationError({"version_id": "Version ID is required."})

        try:
            employee = Employee.objects.get(
                user=request.user,
                status=Employee.EmploymentStatus.ACTIVE,
            )

        except Employee.DoesNotExist:
            raise PermissionDenied("An active employee profile is required.")

        try:
            version = PolicyVersion.objects.get(
                pk=version_id,
                policy=policy,
            )

        except PolicyVersion.DoesNotExist:
            raise ValidationError(
                {"version_id": ("Version does not belong to this policy.")}
            )

        today = timezone.localdate()

        if (
            version.status != PolicyVersion.Status.ACTIVE
            or policy.status != PolicyDocument.Status.ACTIVE
            or not policy.is_active
        ):
            raise ValidationError("Only active policy versions can be acknowledged.")

        if version.effective_date and version.effective_date > today:
            raise ValidationError("This policy version is not effective yet.")

        if version.expiry_date and version.expiry_date < today:
            raise ValidationError("This policy version has expired.")

        with transaction.atomic():

            acknowledgement, created = PolicyAcknowledgement.objects.get_or_create(
                employee=employee,
                policy_version=version,
            )

        if not created:
            return Response(
                {
                    "message": ("This version has already been acknowledged."),
                    "acknowledgement": (
                        PolicyAcknowledgementSerializer(acknowledgement).data
                    ),
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {
                "message": "Policy acknowledged successfully.",
                "acknowledgement": (
                    PolicyAcknowledgementSerializer(acknowledgement).data
                ),
            },
            status=status.HTTP_201_CREATED,
        )

    # ------------------------------------------------------
    # EMPLOYEE ACKNOWLEDGEMENT HISTORY
    # GET /api/ai/policies/my-acknowledgements/
    # ------------------------------------------------------

    @action(
        detail=False,
        methods=["get"],
        url_path="my-acknowledgements",
    )
    def my_acknowledgements(self, request):

        try:
            employee = Employee.objects.get(user=request.user)

        except Employee.DoesNotExist:
            raise PermissionDenied("Employee profile not found.")

        queryset = (
            PolicyAcknowledgement.objects.filter(employee=employee)
            .select_related(
                "employee",
                "policy_version",
                "policy_version__policy",
            )
            .order_by("-acknowledged_at")
        )

        serializer = PolicyAcknowledgementSerializer(
            queryset,
            many=True,
        )

        return Response(serializer.data)

    # ------------------------------------------------------
    # HR ACKNOWLEDGEMENT REPORT
    # GET /api/ai/policies/{id}/report/
    # ------------------------------------------------------

    @action(
        detail=True,
        methods=["get"],
        url_path="report",
    )
    def report(self, request, pk=None):

        policy = self.get_object()

        version_id = request.query_params.get("version_id")

        versions = policy.versions.all()

        if version_id:

            if not versions.filter(pk=version_id).exists():
                raise ValidationError(
                    {"version_id": ("Version does not belong to this policy.")}
                )

            versions = versions.filter(pk=version_id)

        acknowledgements = (
            PolicyAcknowledgement.objects.filter(policy_version__in=versions)
            .select_related(
                "employee",
                "employee__user",
                "policy_version",
            )
            .order_by("-acknowledged_at")
        )

        serializer = PolicyAcknowledgementSerializer(
            acknowledgements,
            many=True,
        )

        return Response(
            {
                "policy": policy.title,
                "total_acknowledgements": acknowledgements.count(),
                "acknowledgements": serializer.data,
            }
        )


# ==========================================================
# POLICY VERSION READ-ONLY VIEWSET
# ==========================================================


class PolicyVersionViewSet(viewsets.ReadOnlyModelViewSet):

    serializer_class = PolicyVersionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        refresh_policy_lifecycle()

        user = self.request.user

        queryset = PolicyVersion.objects.select_related(
            "policy",
            "policy__category",
            "created_by",
        )

        if not is_hr_admin(user):
            queryset = queryset.filter(
                status=PolicyVersion.Status.ACTIVE,
                policy__status=PolicyDocument.Status.ACTIVE,
                policy__is_active=True,
            )

        policy_id = self.request.query_params.get("policy")

        if policy_id:
            queryset = queryset.filter(policy_id=policy_id)

        return queryset.order_by(
            "policy__title",
            "-version_number",
        )
