ERROR_CATALOG: dict[str, tuple[int, str]] = {
    "MALFORMED_REQUEST": (400, "Malformed request"),
    "VALIDATION_FAILED": (400, "Validation failed"),
    "AUTHENTICATION_REQUIRED": (401, "Authentication required"),
    "INVALID_CREDENTIALS": (401, "Invalid credentials"),
    "SESSION_REVOKED": (401, "Session revoked"),
    "CSRF_FAILED": (403, "CSRF check failed"),
    "EMAIL_NOT_VERIFIED": (403, "Email not verified"),
    "EMAIL_ALREADY_VERIFIED": (409, "Email already verified"),
    "TOKEN_EXPIRED": (422, "Token expired or invalid"),
    "ACCOUNT_SUSPENDED": (403, "Account suspended"),
    "ACCOUNT_NOT_SUSPENDED": (409, "Account is not suspended"),
    "ADMIN_REQUIRED": (403, "Administrator required"),
    "NOT_DESIGNATED_APPROVER": (403, "Not a designated approver"),
    "OWNER_CANNOT_APPROVE": (422, "Owner cannot be an approver"),
    "RESOURCE_NOT_FOUND": (404, "Resource not found"),
    "CAPSULE_ALREADY_RELEASED": (409, "Capsule already released"),
    "CAPSULE_ALREADY_ACTIVE": (409, "Capsule already active"),
    "CAPSULE_NOT_ACTIVE": (409, "Capsule is not active"),
    "CAPSULE_LOCKED": (403, "Capsule is locked"),
    "ACCESS_REMOVED": (403, "Access removed"),
    "ACTIVATION_STALE": (409, "Activation is stale"),
    "ACTIVE_CAPSULE_LIMIT": (409, "Active capsule limit reached"),
    "IDEMPOTENCY_KEY_REUSED": (409, "Idempotency key reused"),
    "VERSION_MISMATCH": (412, "Version mismatch"),
    "PRECONDITION_REQUIRED": (428, "Precondition required"),
    "MESSAGE_TOO_LONG": (422, "Message too long"),
    "WEAK_PASSWORD": (422, "Weak password"),
    "RELEASE_DATE_IN_PAST": (422, "Release date out of range"),
    "POLICY_INCOMPLETE": (422, "Release policy incomplete"),
    "RATE_LIMITED": (429, "Too many requests"),
    "SERVICE_UNAVAILABLE": (503, "Service unavailable"),
    "INTERNAL_ERROR": (500, "Internal error"),
}

PROBLEM_CONTENT_TYPE = "application/problem+json"
ERROR_TYPE_BASE = "https://deaddrop.example/errors"
TRACE_ID_HEADER = "X-Request-ID"

ACCOUNT_RATE_LIMIT = 120
ANONYMOUS_RATE_LIMIT = 300
RATE_WINDOW_SECONDS = 60
HEARTBEAT_STALE_SECONDS = 60
BACKUP_STALE_SECONDS = 24 * 60 * 60
