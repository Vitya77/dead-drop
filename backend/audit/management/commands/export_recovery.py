import json

from django.core.management.base import BaseCommand

from audit.models import RecoveryRecord
from core.timeutils import iso

FIELDS = ["id", "kind", "account_ref", "capsule_ref", "participant_ref", "activation_ref", "event_ref"]


class Command(BaseCommand):
    """Print protected recovery evidence as JSON lines for storage outside the database."""

    help = "Export opaque recovery records so they survive restoring an older snapshot."

    def handle(self, *args: object, **options: object) -> None:
        """Write one JSON object per recovery record to stdout.

        :param args: Ignored.
        :param options: Ignored.
        """
        for record in RecoveryRecord.objects.order_by("occurred_at", "id"):
            row = {name: str(getattr(record, name)) if getattr(record, name) else None for name in FIELDS}
            row["occurred_at"] = iso(record.occurred_at)
            self.stdout.write(json.dumps(row))
