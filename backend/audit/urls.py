from django.urls import path

from audit.ops import OpsStatusView

urlpatterns = [path("ops/status", OpsStatusView.as_view())]
