from django.urls import path

from .views import (
    ProjectDetailView,
    ProjectListCreateView,
    ProjectMemberDetailView,
    ProjectMemberListCreateView,
    ProjectTaskListCreateView,
    TaskBulkStatusView,
    TaskDetailView,
)

app_name = "tasks"

urlpatterns = [
    path("projects/", ProjectListCreateView.as_view(), name="project-list-create"),
    path("projects/<uuid:pk>/", ProjectDetailView.as_view(), name="project-detail"),
    path(
        "projects/<uuid:project_id>/members/",
        ProjectMemberListCreateView.as_view(),
        name="project-members",
    ),
    path(
        "projects/<uuid:project_id>/members/<int:user_id>/",
        ProjectMemberDetailView.as_view(),
        name="project-member-detail",
    ),
    path(
        "projects/<uuid:project_id>/tasks/",
        ProjectTaskListCreateView.as_view(),
        name="project-tasks",
    ),
    path(
        "projects/<uuid:project_id>/tasks/bulk-status/",
        TaskBulkStatusView.as_view(),
        name="project-tasks-bulk-status",
    ),
    path("tasks/<uuid:pk>/", TaskDetailView.as_view(), name="task-detail"),
]