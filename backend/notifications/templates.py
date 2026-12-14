from django.conf import settings

from notifications.models import Notification

SUBJECTS = {
    "verify_email": "Verify your Dead Drop email",
    "reset_password": "Reset your Dead Drop password",
    "invitation": "You were invited to a Dead Drop capsule",
    "approval_request": "Your approval is requested",
    "inactivity_warning": "Check in to keep your capsules locked",
    "capsule_released": "A Dead Drop capsule was released to you",
}


def _link(notification: Notification) -> str:
    """Build the authenticated application link for a notice.

    :param notification: The email notice.
    :returns: A URL that carries no capsule text.
    """
    base = settings.FRONTEND_BASE_URL
    payload = notification.payload
    template = payload["template"]
    if template == "verify_email":
        return f"{base}/verify-email?token={payload['token']}"
    if template == "reset_password":
        return f"{base}/reset-password?token={payload['token']}"
    if template == "approval_request":
        return f"{base}/approvals"
    if template == "inactivity_warning":
        return f"{base}/check-in"

    return f"{base}/received/{payload['capsuleId']}"


def build_message(notification: Notification) -> tuple[str, str]:
    """Render the subject and body of a notice from its generic template.

    :param notification: The email notice.
    :returns: ``(subject, body)``; neither contains capsule text.
    """
    subject = SUBJECTS[notification.payload["template"]]
    body = f"{subject}.\n\nOpen this link to continue:\n{_link(notification)}\n"

    return subject, body
