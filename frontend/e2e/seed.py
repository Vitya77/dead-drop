"""Provision synthetic local-only browser-test accounts through the real identity service.

Run from the repository root:
docker compose exec -T api python manage.py shell < frontend/e2e/seed.py
"""
from urllib.parse import urlparse

from django.conf import settings
from identity.models import Account
from identity.services import register

assert urlparse(settings.FRONTEND_BASE_URL).hostname in ("localhost", "127.0.0.1"), "Local demo only"
for role in ("owner", "recipient", "approver", "admin"):
    email = f"{role}.frontend@example.test"
    register(email, "thoughtful future demo 2026", role.capitalize())
    if role == "admin":
        Account.objects.filter(canonical_email=email).update(is_admin=True)
print("Local synthetic accounts ready; verify through the messages captured in Mailpit.")
