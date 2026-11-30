from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from .choices import ProjectRole, TaskStatus
from .models import Project, ProjectMembership, Task

User = get_user_model()


class ProjectSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = ("id", "name", "description", "role", "created_at")
        read_only_fields = ("id", "role", "created_at")

    def get_role(self, obj) -> str | None:
        if hasattr(obj, "user_role"):
            return obj.user_role
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            return (
                ProjectMembership.objects.filter(project=obj, user=request.user)
                .values_list("role", flat=True)
                .first()
            )
        return None

    def create(self, validated_data):
        project = Project.create_with_owner(
            owner=self.context["request"].user,
            name=validated_data["name"],
            description=validated_data.get("description", ""),
        )
        project.user_role = ProjectRole.OWNER
        return project


class ProjectMembershipSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = ProjectMembership
        fields = ("id", "user_id", "username", "email", "role")
        read_only_fields = ("id", "user_id", "username", "email")


class AddMemberSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(
        choices=[ProjectRole.EDITOR, ProjectRole.VIEWER],
        default=ProjectRole.VIEWER,
    )

    def validate_email(self, value):
        user = User.objects.filter(email__iexact=value).first()
        if not user:
            raise serializers.ValidationError("No user found with this email.")
        self.context["target_user"] = user
        return value


class TaskSerializer(serializers.ModelSerializer):
    title = serializers.CharField(max_length=200, required=True, allow_blank=False)

    class Meta:
        model = Task
        fields = (
            "id",
            "project",
            "title",
            "description",
            "status",
            "priority",
            "due_date",
            "assignee",
            "version",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "project", "version", "created_at", "updated_at")

    def validate_due_date(self, value):
        if self.instance is None and value is not None and value < timezone.now():
            raise serializers.ValidationError("Due date cannot be in the past.")
        return value

    def validate_assignee(self, value):
        if value is None:
            return None
        project = self.context.get("project") or (
            self.instance.project if self.instance else None
        )
        is_member = ProjectMembership.objects.filter(
            project=project, user=value
        ).exists()
        if not is_member:
            raise serializers.ValidationError(
                "Assignee must be a member of this project."
            )
        return value


class BulkStatusSerializer(serializers.Serializer):
    task_ids = serializers.ListField(
        child=serializers.UUIDField(),
        min_length=1,
        max_length=100,
    )
    status = serializers.ChoiceField(choices=TaskStatus.choices)