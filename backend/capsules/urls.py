from django.urls import path

from capsules import participation_views, views

urlpatterns = [
    path("approvals/<str:approval_id>", participation_views.ApprovalView.as_view()),
    path("me/check-in", participation_views.CheckInView.as_view()),
    path("capsules", views.CapsuleListView.as_view()),
    path("capsules/<str:capsule_id>", views.CapsuleDetailView.as_view()),
    path("capsules/<str:capsule_id>/activate", views.ActivateView.as_view()),
    path("capsules/<str:capsule_id>/pause", views.PauseView.as_view()),
]
