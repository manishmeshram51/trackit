from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db.models import Case, IntegerField, Value, When
from rest_framework.pagination import CursorPagination

from .choices import TaskPriority


class TaskCursorPagination(CursorPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
    ordering = "-created_at"

def filter_and_order_tasks(queryset, params):
    status_val = params.get("status")
    if status_val:
        queryset = queryset.filter(status=status_val)

    priority_val = params.get("priority")
    if priority_val:
        queryset = queryset.filter(priority=priority_val)

    assignee_val = params.get("assignee")
    if assignee_val:
        queryset = queryset.filter(assignee_id=assignee_val)

    q = params.get("q", "").strip()
    if q:
        vector = SearchVector("title", "description", config="english")
        query = SearchQuery(q, config="english")
        queryset = queryset.annotate(search=vector).filter(search=query)

    return queryset


def get_cursor_ordering(params) -> tuple:
    raw = params.get("ordering", "").strip()
    if raw in ("due_date", "-due_date"):
        return (raw, "id")
    if raw in ("priority", "-priority"):
        return ("priority_rank", "id") if raw == "priority" else ("-priority_rank", "id")
    return ("-created_at", "id")


def annotate_priority_rank(queryset):
    return queryset.annotate(
        priority_rank=Case(
            When(priority=TaskPriority.LOW, then=Value(1)),
            When(priority=TaskPriority.MEDIUM, then=Value(2)),
            When(priority=TaskPriority.HIGH, then=Value(3)),
            default=Value(0),
            output_field=IntegerField(),
        )
    )