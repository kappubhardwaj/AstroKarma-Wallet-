from django.urls import path

from . import views

app_name = "consultations"

urlpatterns = [
    path(
        "",
        views.SessionListCreateView.as_view(),
        name="session-list-create",
    ),
    path(
        "<uuid:pk>/",
        views.SessionDetailView.as_view(),
        name="session-detail",
    ),
    path(
        "<uuid:pk>/assign/",
        views.SessionAssignView.as_view(),
        name="session-assign",
    ),
    path(
        "<uuid:pk>/accept/",
        views.SessionAcceptView.as_view(),
        name="session-accept",
    ),
    path(
        "<uuid:pk>/start/",
        views.SessionStartView.as_view(),
        name="session-start",
    ),
    path(
        "<uuid:pk>/end/",
        views.SessionEndView.as_view(),
        name="session-end",
    ),
    path(
        "<uuid:pk>/bill/",
        views.SessionBillView.as_view(),
        name="session-bill",
    ),
    path(
        "<uuid:pk>/cancel/",
        views.SessionCancelView.as_view(),
        name="session-cancel",
    ),
    path(
        "<uuid:pk>/simulate/",
        views.SessionSimulateView.as_view(),
        name="session-simulate",
    ),
]
