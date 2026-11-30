from django.shortcuts import render
from django.db import IntegrityError, transaction
from django.db.models import F, OuterRef, Subquery
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .choices import ProjectRole, TaskStatus
from .filters import (
    TaskCursorPagination,
    annotate_priority_rank,
    filter_and_order_tasks,
    get_cursor_ordering,
)
from .models import Project, ProjectMembership, Task
from .permissions import ProjectRolePermission
from .serializers import (
    AddMemberSerializer,
    BulkStatusSerializer,
    ProjectMembershipSerializer,
    ProjectSerializer,
    TaskSerializer,
)

# Create your views here.

class ProjectListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        role_subquery = ProjectMembership.objects.filter(
            project=OuterRef("pk"), user=user
        ).values("role")[:1]

        return (
            Project.objects.filter(memberships__user=user)
            .annotate(user_role=Subquery(role_subquery))
            .distinct()
        )


class ProjectDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ProjectSerializer
    permission_classes = [ProjectRolePermission]
    role_by_method = {
        "GET": ProjectRole.VIEWER,
        "PATCH": ProjectRole.EDITOR,
        "DELETE": ProjectRole.OWNER,
    }

    def get_queryset(self):
        role_subquery = ProjectMembership.objects.filter(
            project=OuterRef("pk"), user=self.request.user
        ).values("role")[:1]
        return Project.objects.annotate(user_role=Subquery(role_subquery))


class ProjectMemberListCreateView(generics.ListCreateAPIView):
    permission_classes = [ProjectRolePermission]
    role_by_method = {
        "GET": ProjectRole.VIEWER,
        "POST": ProjectRole.OWNER,
    }

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AddMemberSerializer
        return ProjectMembershipSerializer

    def get_queryset(self):
        return ProjectMembership.objects.filter(
            project=self.request.project
        ).select_related("user")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target_user = serializer.context["target_user"]
        role = serializer.validated_data["role"]

        try:
            membership = ProjectMembership.objects.create(
                project=request.project,
                user=target_user,
                role=role,
            )
        except IntegrityError:
            raise ValidationError({"email": "User is already a member of this project."})

        out = ProjectMembershipSerializer(membership)
        return Response(out.data, status=status.HTTP_201_CREATED)


class ProjectMemberDetailView(APIView):
    permission_classes = [ProjectRolePermission]
    min_role = ProjectRole.OWNER

    def _get_target_membership(self, project, user_id) -> ProjectMembership:
        return get_object_or_404(
            ProjectMembership.objects.select_related("user"),
            project=project,
            user_id=user_id,
        )

    def patch(self, request, project_id, user_id):
        membership = self._get_target_membership(request.project, user_id)

        # Rule 2: Owner can't demote themselves (and nobody can assign a second owner)
        if membership.role == ProjectRole.OWNER or membership.user_id == request.user.id:
            raise ValidationError({"role": "The project owner cannot demote themselves."})

        new_role = request.data.get("role")
        if new_role not in (ProjectRole.EDITOR, ProjectRole.VIEWER):
            raise ValidationError({"role": "Role must be 'editor' or 'viewer'."})

        membership.role = new_role
        membership.save(update_fields=["role"])
        return Response(ProjectMembershipSerializer(membership).data)

    @transaction.atomic
    def delete(self, request, project_id, user_id):
        membership = self._get_target_membership(request.project, user_id)

        # Rule 2: Owner can't remove themselves
        if membership.role == ProjectRole.OWNER or membership.user_id == request.user.id:
            raise ValidationError({"detail": "The project owner cannot remove themselves."})

        # Rule 2: Unassign open tasks in the same transaction
        Task.objects.filter(
            project=request.project,
            assignee_id=user_id,
        ).exclude(status=TaskStatus.DONE).update(assignee=None)

        membership.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjectTaskListCreateView(generics.ListCreateAPIView):
    serializer_class = TaskSerializer
    permission_classes = [ProjectRolePermission]
    pagination_class = TaskCursorPagination
    role_by_method = {
        "GET": ProjectRole.VIEWER,
        "POST": ProjectRole.EDITOR,
    }

    def get_queryset(self):
        # Single joined query (`select_related`) -> constant query count for any page_size
        qs = Task.objects.filter(project=self.request.project).select_related("assignee")
        qs = filter_and_order_tasks(qs, self.request.query_params)
        if "priority" in self.request.query_params.get("ordering", ""):
            qs = annotate_priority_rank(qs)
        return qs

    def get_paginator(self):
        paginator = super().get_paginator()
        paginator.ordering = get_cursor_ordering(self.request.query_params)
        return paginator

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["project"] = getattr(self.request, "project", None)
        return ctx

    def perform_create(self, serializer):
        serializer.save(project=self.request.project)


class TaskDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TaskSerializer
    permission_classes = [ProjectRolePermission]
    role_by_method = {
        "GET": ProjectRole.VIEWER,
        "PATCH": ProjectRole.EDITOR,
        "DELETE": ProjectRole.EDITOR,
    }

    def get_queryset(self):
        return Task.objects.select_related("project", "assignee")

    def _parse_if_match(self, request) -> int:
        raw = request.headers.get("If-Match")
        if raw is None:
            raise ValidationError({"detail": "If-Match header with task version is required."})
        cleaned = raw.strip().strip('"')
        if cleaned.startswith("W/"):
            cleaned = cleaned[2:].strip('"')
        try:
            return int(cleaned)
        except ValueError:
            raise ValidationError({"detail": "If-Match header must be an integer version."})

    def partial_update(self, request, *args, **kwargs):
        task = self.get_object()
        expected_version = self._parse_if_match(request)

        serializer = self.get_serializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        update_fields = dict(serializer.validated_data)
        update_fields["version"] = F("version") + 1

        # Rule 3: Single conditional UPDATE in PostgreSQL (no read-then-write race)
        rows_updated = Task.objects.filter(
            pk=task.pk,
            version=expected_version,
        ).update(**update_fields)

        fresh_task = Task.objects.select_related("assignee").get(pk=task.pk)
        if rows_updated == 0:
            return Response(
                TaskSerializer(fresh_task).data,
                status=status.HTTP_409_CONFLICT,
            )

        return Response(TaskSerializer(fresh_task).data, status=status.HTTP_200_OK)


class TaskBulkStatusView(APIView):
    permission_classes = [ProjectRolePermission]
    min_role = ProjectRole.EDITOR

    @transaction.atomic
    def post(self, request, project_id):
        serializer = BulkStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        task_ids = serializer.validated_data["task_ids"]
        new_status = serializer.validated_data["status"]

        unique_ids = list(dict.fromkeys(task_ids))
        valid_ids = set(
            Task.objects.filter(
                project=request.project,
                id__in=unique_ids,
            ).values_list("id", flat=True)
        )

        failing_ids = [str(tid) for tid in unique_ids if tid not in valid_ids]
        if failing_ids:
            # Rule 4: All-or-nothing — nothing changes and failing IDs are returned
            return Response(
                {
                    "detail": "One or more tasks do not belong to this project.",
                    "failing_ids": failing_ids,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        updated_count = Task.objects.filter(
            project=request.project,
            id__in=unique_ids,
        ).update(
            status=new_status,
            version=F("version") + 1,
        )

        return Response(
            {"updated": updated_count, "status": new_status},
            status=status.HTTP_200_OK,
        )