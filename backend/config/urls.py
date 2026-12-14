from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("core.urls")),
    path("api/v1/", include("identity.urls")),
    path("api/v1/", include("capsules.urls")),
    path("api/v1/", include("notifications.urls")),
    path("api/v1/", include("administration.urls")),
    path("api/v1/", include("audit.urls")),
]
