from django.urls import path

from notifications import views

urlpatterns = [
    path("notifications", views.NotificationListView.as_view()),
    path("notifications/<str:notification_id>/read", views.NotificationReadView.as_view()),
]
