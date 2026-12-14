import json
from argparse import ArgumentParser
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils.dateparse import parse_datetime

from audit.models import RecoveryRecord
from audit.reconcile import reconcile

REF_FIELDS = ["account_ref", "capsule_ref", "participant_ref", "activation_ref", "event_ref"]


def load_evidence(path: Path) -> int:
    """Insert exported recovery records that the restored snapshot does not contain.

    :param path: JSON-lines file written by ``export_recovery``.
    :returns: Number of records added.
    """
    added = 0
    for line in path.read_text().splitlines():
        row = json.loads(line)
        defaults = {name: row[name] for name in REF_FIELDS} | {"kind": row["kind"]}
        record, created = RecoveryRecord.objects.get_or_create(id=row["id"], defaults=defaults)
        if created:
            RecoveryRecord.objects.filter(pk=record.pk).update(occurred_at=parse_datetime(row["occurred_at"]))
            added += 1

    return added


class Command(BaseCommand):
    """Apply protected recovery evidence after restoring a snapshot."""

    help = "Re-apply deletions, access removals and known releases recorded outside the restored snapshot."

    def add_arguments(self, parser: ArgumentParser) -> None:
        """Declare the optional evidence file.

        :param parser: The command's argument parser.
        """
        parser.add_argument("--evidence", type=Path, help="JSON-lines file from export_recovery to load first.")

    def handle(self, *args: object, **options: object) -> None:
        """Load external evidence, then reconcile and print what changed.

        :param args: Ignored.
        :param options: Parsed command options.
        """
        evidence = options["evidence"]
        if evidence is not None:
            self.stdout.write(f"evidence records added: {load_evidence(evidence)}")
        changed = reconcile()
        self.stdout.write(f"reconciled: {dict(changed) or 'nothing to change'}")
