from django.urls import path

from capsules import views

urlpatterns = [
    path("capsules", views.CapsuleListView.as_view()),
    path("capsules/<str:capsule_id>", views.CapsuleDetailView.as_view()),
    path("capsules/<str:capsule_id>/activate", views.ActivateView.as_view()),
    path("capsules/<str:capsule_id>/pause", views.PauseView.as_view()),
]
