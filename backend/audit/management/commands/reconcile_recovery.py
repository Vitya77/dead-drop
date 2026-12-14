from django.core.management.base import BaseCommand

from audit.reconcile import reconcile


class Command(BaseCommand):
    """Apply protected recovery evidence after restoring a snapshot."""

    help = "Re-apply deletions, access removals and known releases recorded outside the restored snapshot."

    def handle(self, *args: object, **options: object) -> None:
        """Run the reconciliation and print what changed.

        :param args: Ignored.
        :param options: Ignored.
        """
        changed = reconcile()
        self.stdout.write(f"reconciled: {dict(changed) or 'nothing to change'}")
