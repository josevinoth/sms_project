from django.core.management.base import BaseCommand

from sms_app.services.halt_digest_service import send_halt_digest_email


class Command(BaseCommand):
    help = "Send twice-daily (9 AM / 6 PM) Loading & Unloading Halt Digest email to Email Master recipients."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview halt counts and recipients without sending the email.",
        )
        parser.add_argument(
            "--hours",
            type=float,
            default=None,
            help="Override halt threshold hours (default: settings.HALT_THRESHOLD_HOURS = 6.0).",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        hours = options["hours"]
        result = send_halt_digest_email(dry_run=dry_run, threshold_hours=hours)

        self.stdout.write(
            f"Halt Digest Summary | Loading: {result['loading_count']}, "
            f"Unloading: {result['unloading_count']}, "
            f"To: {len(result['to'])}, CC: {len(result['cc'])}, "
            f"Sent: {result['sent']}"
        )
        if dry_run:
            self.stdout.write(self.style.WARNING(f"[DRY-RUN] Subject: {result['subject']}"))
