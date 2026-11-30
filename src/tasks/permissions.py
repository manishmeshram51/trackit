from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .choices import ProjectRole
from .models import Project, ProjectMembership, Task

ROLE_RANK = {
    ProjectRole.VIEWER: 1,
    ProjectRole.EDITOR: 2,
    ProjectRole.OWNER: 3,
}


class ProjectRolePermission(BasePermission):
    """
    Single source of truth for Project, Membership, and Task access control:
    - Non-members -> 404
    - Members below required role -> 403
    Views specify required_role_by_method or min_role (defaults: SAFE_METHODS -> VIEWER, write -> EDITOR).
    """

    def _resolve_project(self, view, obj=None) -> Project:
        if isinstance(obj, Project):
            return obj
        if isinstance(obj, Task):
            return obj.project
        if isinstance(obj, ProjectMembership):
            return obj.project

        project_id = view.kwargs.get("project_id")
        if project_id:
            return get_object_or_404(Project, pk=project_id)

        raise Http404

    def _required_role(self, request, view) -> str:
        role_map = getattr(view, "role_by_method", None)
        if role_map and request.method in role_map:
            return role_map[request.method]
        if hasattr(view, "min_role"):
            return view.min_role
        return ProjectRole.VIEWER if request.method in SAFE_METHODS else ProjectRole.EDITOR

    def _check_membership(self, request, view, obj=None) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False

        project = self._resolve_project(view, obj)
        membership = (
            ProjectMembership.objects.filter(project=project, user=request.user)
            .only("role", "project_id", "user_id")
            .first()
        )
        if membership is None:
            raise Http404

        # Cache on request so views/serializers don't re-query membership
        request.project = project
        request.membership = membership

        required = self._required_role(request, view)
        return ROLE_RANK[membership.role] >= ROLE_RANK[required]

    def has_permission(self, request, view) -> bool:
        if not request.user or not request.user.is_authenticated:
            return False
        if "project_id" in view.kwargs:
            return self._check_membership(request, view)
        return True

    def has_object_permission(self, request, view, obj) -> bool:
        return self._check_membership(request, view, obj)