from django.core.management.base import BaseCommand, CommandError
from notifications.services import SmsNotificationService


class Command(BaseCommand):
    help = 'Send a test SMS to every configured alert number'

    def handle(self, *args, **options):
        service = SmsNotificationService()
        results = service.send_test_message()

        if not results:
            raise CommandError('No SMS alert numbers configured.')

        failed = False
        for number, success, detail in results:
            if success:
                self.stdout.write(self.style.SUCCESS(f'{number}: {detail}'))
            else:
                failed = True
                self.stdout.write(self.style.ERROR(f'{number}: {detail}'))

        if failed:
            raise CommandError('Some test SMS messages failed to send.')
