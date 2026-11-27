from django.contrib import admin

from .models import Project, ProjectMembership, Task


class ProjectMembershipInline(admin.TabularInline):
    model = ProjectMembership
    extra = 1
    autocomplete_fields = ("user",)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "created_at")
    search_fields = ("name", "description")
    readonly_fields = ("id", "created_at")
    inlines = [ProjectMembershipInline]


@admin.register(ProjectMembership)
class ProjectMembershipAdmin(admin.ModelAdmin):
    list_display = ("id", "project", "user", "role")
    list_filter = ("role",)
    search_fields = ("project__name", "user__email", "user__username")
    autocomplete_fields = ("project", "user")


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "project",
        "status",
        "priority",
        "assignee",
        "version",
        "due_date",
        "updated_at",
    )
    list_filter = ("status", "priority", "project")
    search_fields = ("title", "description", "assignee__email")
    readonly_fields = ("id", "version", "created_at", "updated_at")
    autocomplete_fields = ("project", "assignee")