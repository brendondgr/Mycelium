"""Routes under ``api/tools/fulltext/``. POST routes answer with and without
the trailing slash (the dev proxy strips it)."""

from django.urls import path

from . import views

urlpatterns = [
    path("sources/", views.SourcesView.as_view(), name="fulltext-sources"),
    path("limits/", views.LimitsView.as_view(), name="fulltext-limits"),
    path("help/", views.HelpView.as_view(), name="fulltext-help"),
    path("help/<slug:topic>/", views.HelpView.as_view(), name="fulltext-help-topic"),
    path("items/<uuid:content_id>/", views.ItemView.as_view(), name="fulltext-item"),
    path("check/", views.CheckView.as_view(), name="fulltext-check"),
    path("check", views.CheckView.as_view()),
    path("requests/", views.RequestsView.as_view(), name="fulltext-requests"),
    path("requests", views.RequestsView.as_view()),
    path(
        "requests/<uuid:request_id>/",
        views.RequestView.as_view(),
        name="fulltext-request",
    ),
    path(
        "requests/<uuid:request_id>/retry/",
        views.RetryView.as_view(),
        name="fulltext-request-retry",
    ),
    path("requests/<uuid:request_id>/retry", views.RetryView.as_view()),
    path(
        "documents/<uuid:document_id>/",
        views.DocumentView.as_view(),
        name="fulltext-document",
    ),
    path(
        "documents/<uuid:document_id>/markdown/",
        views.DocumentMarkdownView.as_view(),
        name="fulltext-document-markdown",
    ),
    path(
        "documents/<uuid:document_id>/file/",
        views.DocumentFileView.as_view(),
        name="fulltext-document-file",
    ),
]
