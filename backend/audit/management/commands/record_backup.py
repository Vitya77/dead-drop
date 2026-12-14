from django.core.management.base import BaseCommand

from audit.services import touch_heartbeat


class Command(BaseCommand):
    """Record that a verified backup completed, so backup age can be monitored."""

    help = "Mark the backup heartbeat; called by the backup script after a successful upload."

    def handle(self, *args: object, **options: object) -> None:
        """Touch the backup heartbeat.

        :param args: Ignored.
        :param options: Ignored.
        """
        touch_heartbeat("backup")
        self.stdout.write("backup heartbeat recorded")
