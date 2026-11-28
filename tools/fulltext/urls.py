"""Routes under ``api/tools/fulltext/``.

Every route answers with and without the trailing slash: the app's dev proxy
strips it, and Django's slash redirect would then loop (GET) or fail (POST).
"""

from django.urls import path

from . import views


def both(route: str, view, name: str):
    """``route`` (ending in a slash) and the same route without it."""
    return [path(route, view, name=name), path(route.rstrip("/"), view)]


urlpatterns = [
    *both("sources/", views.SourcesView.as_view(), "fulltext-sources"),
    *both("limits/", views.LimitsView.as_view(), "fulltext-limits"),
    *both("help/", views.HelpView.as_view(), "fulltext-help"),
    *both("help/<slug:topic>/", views.HelpView.as_view(), "fulltext-help-topic"),
    *both("items/<uuid:content_id>/", views.ItemView.as_view(), "fulltext-item"),
    *both("check/", views.CheckView.as_view(), "fulltext-check"),
    *both("requests/", views.RequestsView.as_view(), "fulltext-requests"),
    *both(
        "requests/<uuid:request_id>/", views.RequestView.as_view(), "fulltext-request"
    ),
    *both(
        "requests/<uuid:request_id>/retry/",
        views.RetryView.as_view(),
        "fulltext-request-retry",
    ),
    *both(
        "documents/<uuid:document_id>/",
        views.DocumentView.as_view(),
        "fulltext-document",
    ),
    *both(
        "documents/<uuid:document_id>/markdown/",
        views.DocumentMarkdownView.as_view(),
        "fulltext-document-markdown",
    ),
    *both(
        "documents/<uuid:document_id>/file/",
        views.DocumentFileView.as_view(),
        "fulltext-document-file",
    ),
]
