from django.urls import path

from administration import views

urlpatterns = [
    path("admin/accounts", views.AccountListView.as_view()),
    path("admin/accounts/<str:account_id>/suspension", views.SuspensionView.as_view()),
    path("admin/notifications/failed", views.FailedEmailListView.as_view()),
    path("admin/notifications/<str:notification_id>/retry", views.RetryEmailView.as_view()),
]
