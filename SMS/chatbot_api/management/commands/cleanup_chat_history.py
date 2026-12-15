from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from chatbot_api.models import ChatHistory, ChatConversation


class Command(BaseCommand):
    help = "Delete chat messages older than 7 days"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview old messages without deleting them"
        )

    def handle(self, *args, **options):
        cutoff_date = timezone.now() - timedelta(days=7)

        old_messages = ChatHistory.objects.filter(
            created_at__lt=cutoff_date
        )

        message_count = old_messages.count()

        empty_conversations = ChatConversation.objects.filter(
            messages__isnull=True
        )

        conversation_count = empty_conversations.count()

        if options["dry_run"]:
            self.stdout.write(
                f"DRY RUN: {message_count} old messages "
                f"and {conversation_count} empty conversations found."
            )
            return

        old_messages.delete()

        # Recheck after deleting old messages
        empty_conversations = ChatConversation.objects.filter(
            messages__isnull=True
        )

        conversation_count = empty_conversations.count()
        empty_conversations.delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Cleanup completed: {message_count} old messages "
                f"and {conversation_count} empty conversations deleted."
            )
        )