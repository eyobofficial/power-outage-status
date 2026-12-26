from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from . import services
from .models import PowerNotification
from .services import SmsNotificationService

NUMBERS = ["+251900000001", "+251900000002"]


class SmsRetryTests(TestCase):
    def setUp(self):
        self.svc = SmsNotificationService()
        self.sent = []
        self.fail = set()
        mock.patch.object(self.svc, "_alert_numbers", return_value=NUMBERS).start()
        mock.patch.object(self.svc, "_send_sms", side_effect=self._fake_send).start()
        self.addCleanup(mock.patch.stopall)
        self.n = PowerNotification.objects.create(power_is_on=True)

    def _fake_send(self, number, message):
        self.sent.append(number)
        if number in self.fail:
            return False, f"{number}: modem unreachable"
        return True, None

    def _run(self):
        self.svc.send_pending_notifications()
        self.n.refresh_from_db()

    def _expire_backoff(self):
        PowerNotification.objects.filter(pk=self.n.pk).update(
            sms_last_attempt_at=timezone.now() - timedelta(days=1))

    def test_all_succeed(self):
        self._run()
        self.assertTrue(self.n.sms_sent)
        self.assertEqual(self.sent, NUMBERS)

    def test_retry_only_failed_number(self):
        self.fail = {NUMBERS[1]}
        self._run()
        self.assertFalse(self.n.sms_sent)
        self.assertEqual(self.sent, NUMBERS)
        self.fail = set()
        self._expire_backoff()
        self._run()
        self.assertTrue(self.n.sms_sent)
        self.assertEqual(self.sent, NUMBERS + [NUMBERS[1]])  # no resend to #1

    def test_backoff_skips_early_retry(self):
        self.fail = {NUMBERS[1]}
        self._run()
        self._run()  # within backoff window: nothing sent
        self.assertEqual(self.n.sms_attempts, 1)
        self.assertEqual(len(self.sent), 2)

    def test_gives_up_after_max_attempts(self):
        self.fail = set(NUMBERS)
        for _ in range(services.SMS_MAX_ATTEMPTS + 5):
            self._expire_backoff()
            self._run()
        self.assertEqual(self.n.sms_attempts, services.SMS_MAX_ATTEMPTS)
        self.assertFalse(self.n.sms_sent)
