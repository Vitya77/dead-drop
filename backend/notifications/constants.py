from datetime import timedelta

EMAIL_RETRY_DELAYS = [
    timedelta(0),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
    timedelta(hours=24),
]
EMAIL_MAX_ATTEMPTS = len(EMAIL_RETRY_DELAYS)
