from datetime import timedelta

MAX_MESSAGE_LENGTH = 20_000
MAX_TITLE_LENGTH = 120
MAX_PARTICIPANTS = 10
MAX_ACTIVE_CAPSULES = 20
MAX_HORIZON_YEARS = 5
MIN_INACTIVITY_DAYS = 1
MAX_INACTIVITY_DAYS = 365
INACTIVITY_GRACE = timedelta(days=7)
# One day under the 30-day limit so the periodic purge still meets the deadline.
DELETION_PURGE_DELAY = timedelta(days=29)
IDEMPOTENCY_TTL = timedelta(hours=24)
DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100
