from django.urls import path

from capsules import participation_views, received_views, views

urlpatterns = [
    path("approvals/<str:approval_id>", participation_views.ApprovalView.as_view()),
    path("me/check-in", participation_views.CheckInView.as_view()),
    path("approvals", received_views.ApprovalRequestListView.as_view()),
    path("received", received_views.ReceivedListView.as_view()),
    path("received/<str:capsule_id>", received_views.ReceivedDetailView.as_view()),
    path("received/<str:capsule_id>/content", received_views.ReceivedContentView.as_view()),
    path("received/<str:capsule_id>/dismiss", received_views.DismissView.as_view()),
    path("received/<str:capsule_id>/remove-access", received_views.RemoveAccessView.as_view()),
    path("capsules", views.CapsuleListView.as_view()),
    path("capsules/<str:capsule_id>", views.CapsuleDetailView.as_view()),
    path("capsules/<str:capsule_id>/activate", views.ActivateView.as_view()),
    path("capsules/<str:capsule_id>/history", views.HistoryView.as_view()),
    path("capsules/<str:capsule_id>/pause", views.PauseView.as_view()),
]
