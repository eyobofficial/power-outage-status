import logging
import os
from datetime import timedelta
import subprocess
import requests
from decouple import config
from django.conf import settings
from django.utils import timezone
from .models import TelegramSubscriber, PowerNotification

logger = logging.getLogger(__name__)

SEND_SMS_BIN = "/home/eyob/bin/send-sms"
# Retry limits for a failed SMS. Each SMS costs airtime, and hammering the
# modem every minute risks carrier grey-listing, so failed numbers are retried
# with exponential backoff (1, 2, 4 ... minutes, capped at SMS_MAX_BACKOFF_MIN)
# and given up on after SMS_MAX_ATTEMPTS attempts.
SMS_MAX_ATTEMPTS = config("SMS_MAX_ATTEMPTS", default=10, cast=int)
SMS_MAX_BACKOFF_MIN = config("SMS_MAX_BACKOFF_MIN", default=60, cast=int)
MODEM_CONF = os.path.expanduser("~/.config/huawei-modem.conf")


class SmsNotificationService:
    """Send power status changes as SMS via the Huawei modem's send-sms script.

    Destination numbers are the union of SMS_ALERT_NUMBERS (comma-separated,
    from .env or the environment), the legacy SMS_ALERT_NUMBER environment
    variable, and ALERT_NUMBER in ~/.config/huawei-modem.conf (the same number
    the balance guardian alerts). Sent-state is tracked on
    PowerNotification.sms_* fields, independently of the Telegram channel.
    Delivery is tracked per number (sms_delivered_to): a retry goes only to
    the numbers that failed, never again to one that already got the SMS.
    Retries back off exponentially and stop after SMS_MAX_ATTEMPTS.
    """

    def _alert_numbers(self):
        numbers = []
        for value in (
            config("SMS_ALERT_NUMBERS", default=""),
            os.environ.get("SMS_ALERT_NUMBER", ""),
        ):
            numbers.extend(n.strip() for n in value.split(",") if n.strip())
        try:
            with open(MODEM_CONF) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("ALERT_NUMBER="):
                        number = line.split("=", 1)[1].strip()
                        if number:
                            numbers.append(number)
        except OSError as e:
            logger.warning(f"Could not read modem config {MODEM_CONF}: {e}")
        return list(dict.fromkeys(numbers))

    def _send_sms(self, number, message):
        """Send one SMS. Returns (success, error_detail)."""
        try:
            subprocess.run(
                [SEND_SMS_BIN, number, message],
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
            return True, None
        except subprocess.TimeoutExpired:
            return False, f"{number}: send-sms timed out"
        except subprocess.CalledProcessError as e:
            return False, f"{number}: {(e.stderr or e.stdout or str(e)).strip()}"
        except Exception as e:
            return False, f"{number}: {e}"

    def send_pending_notifications(self):
        """Send the latest notification by SMS if not already sent by SMS."""
        notification = PowerNotification.objects.order_by("-created_at").first()
        if notification is None or notification.sms_sent:
            return
        if notification.sms_attempts >= SMS_MAX_ATTEMPTS:
            return  # gave up; error is kept in sms_last_error
        if notification.sms_attempts and notification.sms_last_attempt_at:
            backoff = min(2 ** (notification.sms_attempts - 1), SMS_MAX_BACKOFF_MIN)
            if timezone.now() < notification.sms_last_attempt_at + timedelta(minutes=backoff):
                return

        numbers = self._alert_numbers()
        if not numbers:
            logger.warning("No SMS alert numbers configured; skipping SMS notification.")
            return

        delivered = [n for n in notification.sms_delivered_to.split(",") if n]
        pending = [n for n in numbers if n not in delivered]

        # ✅/❌ instead of Telegram's 🟢/🔴: the modem firmware corrupts
        # non-BMP emoji (surrogate pairs) in SMS; these are BMP-safe like ⚡.
        status = "✅ ON" if notification.power_is_on else "❌ OFF"
        local_timestamp = timezone.localtime(notification.created_at)
        message = (
            f"⚡ Power Status: {status}\n"
            f"Time: {local_timestamp.strftime('%H:%M %b %d, %Y')}"
        )

        errors = []
        for number in pending:
            success, error = self._send_sms(number, message)
            if success:
                delivered.append(number)
                logger.info(f"Power SMS notification sent to {number}.")
            else:
                errors.append(error)
                logger.error(f"Power SMS notification failed: {error}")

        notification.sms_attempts += 1
        notification.sms_last_attempt_at = timezone.now()
        notification.sms_delivered_to = ",".join(delivered)
        if errors:
            notification.sms_last_error = "; ".join(errors)
            if notification.sms_attempts >= SMS_MAX_ATTEMPTS:
                logger.error(
                    f"Giving up on SMS for notification {notification.pk} "
                    f"after {notification.sms_attempts} attempts."
                )
        else:
            notification.sms_sent = True
            notification.sms_sent_at = timezone.now()
        notification.save()

    def send_test_message(self):
        """Send a test SMS to every configured number.

        Returns a list of (number, success, detail) tuples. Does not touch
        PowerNotification rows.
        """
        numbers = self._alert_numbers()
        message = (
            "🧪 Test Message\n"
            "This is a test SMS from your Power Status Tracker. "
            "If you receive this, SMS notifications are working!"
        )
        results = []
        for number in numbers:
            success, error = self._send_sms(number, message)
            results.append((number, success, error or "sent"))
        return results


class TelegramNotificationService:
    """Service for sending Telegram notifications about power status changes."""
    
    def __init__(self):
        self.bot_token = getattr(settings, 'TELEGRAM_BOT_TOKEN', None)
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}" if self.bot_token else None

    def send_pending_notifications(self):
        """Check the last notification and send it if it hasn't been sent yet."""
        if not self.bot_token:
            logger.warning("Telegram bot token not configured. Skipping notification.")
            return

        notification = PowerNotification.objects.order_by('-created_at').first()
        if notification is None or notification.is_sent:
            return

        subscribers = TelegramSubscriber.objects.filter(is_active=True)
        if not subscribers.exists():
            logger.info("No active Telegram subscribers found.")
            return

        message = self._prepare_notification_message(notification)

        try:
            for subscriber in subscribers:
                self._send_message_to_subscriber(subscriber, message)

            notification.is_sent = True
            notification.sent_at = timezone.now()
            notification.attempts += 1
            notification.save()
            logger.info("Power notification sent successfully.")
        except Exception as e:
            notification.attempts += 1
            notification.last_error = str(e)
            notification.save()
            logger.error(f"Failed to send power notification: {e}")

    def _prepare_notification_message(self, notification: PowerNotification) -> str:
        """Prepare the notification message based on a PowerNotification record."""
        status = "🟢 ON" if notification.power_is_on else "🔴 OFF"

        local_timestamp = timezone.localtime(notification.created_at)
        timestamp = local_timestamp.strftime("%H:%M %b %d, %Y")
        
        message = f"⚡ Power Status: {status}\n"
        message += f"Time: {timestamp}\n"
        
        return message
    
    def _send_message_to_subscriber(self, subscriber: TelegramSubscriber, message: str):
        """Send message to a specific subscriber. Raises on failure."""
        url = f"{self.base_url}/sendMessage"
        data = {
            'chat_id': subscriber.chat_id,
            'text': message,
            'parse_mode': 'HTML'
        }

        response = requests.post(url, data=data, timeout=10)
        response.raise_for_status()

        result = response.json()
        if result.get('ok'):
            logger.info(f"Notification sent to subscriber {subscriber.chat_id}")
        else:
            description = result.get('description', '')
            self._handle_telegram_error(subscriber, description)
            raise RuntimeError(
                f"Telegram API error for subscriber {subscriber.chat_id}: {description}"
            )
    
    def _handle_telegram_error(self, subscriber: TelegramSubscriber, error_description: str):
        """Handle Telegram API errors and deactivate subscribers if necessary."""
        error_lower = error_description.lower()
        if "chat not found" in error_lower or "blocked" in error_lower or "user deactivated" in error_lower:
            subscriber.is_active = False
            subscriber.save()
            logger.warning(f"Deactivated subscriber {subscriber.chat_id} due to Telegram error: {error_description}")
    
    def add_subscriber(self, chat_id: int, username: str = "", name: str = ""):
        """Add a new Telegram subscriber."""
        try:
            subscriber, created = TelegramSubscriber.objects.get_or_create(
                chat_id=chat_id,
                defaults={
                    'username': username,
                    'name': name,
                    'is_active': True
                }
            )
            
            if not created:
                # Update existing subscriber
                subscriber.username = username
                subscriber.name = name
                subscriber.is_active = True
                subscriber.save()
            
            logger.info(f"Subscriber {'added' if created else 'updated'}: {chat_id}")
            return subscriber
            
        except Exception as e:
            logger.error(f"Error adding subscriber {chat_id}: {e}")
            return None
    
    def remove_subscriber(self, chat_id: int):
        """Remove a Telegram subscriber."""
        try:
            subscriber = TelegramSubscriber.objects.get(chat_id=chat_id)
            subscriber.is_active = False
            subscriber.save()
            logger.info(f"Subscriber deactivated: {chat_id}")
            return True
        except TelegramSubscriber.DoesNotExist:
            logger.warning(f"Subscriber not found: {chat_id}")
            return False
        except Exception as e:
            logger.error(f"Error removing subscriber {chat_id}: {e}")
            return False
    
    def send_test_message(self, chat_id: int):
        """Send a test message to verify the bot is working."""
        if not self.bot_token:
            return False, "Telegram bot token not configured"
        
        try:
            message = "🧪 Test Message\n\nThis is a test notification from your Power Status Tracker bot. If you receive this message, the bot is working correctly!"
            
            url = f"{self.base_url}/sendMessage"
            data = {
                'chat_id': chat_id,
                'text': message
            }
            
            response = requests.post(url, data=data, timeout=10)
            response.raise_for_status()
            
            result = response.json()
            if result.get('ok'):
                return True, "Test message sent successfully"
            else:
                return False, f"Telegram API error: {result.get('description')}"
                
        except requests.exceptions.RequestException as e:
            return False, f"Request error: {e}"
        except Exception as e:
            return False, f"Unexpected error: {e}"
    
    def get_bot_info(self):
        """Get information about the bot."""
        if not self.bot_token:
            return None, "Telegram bot token not configured"
        
        try:
            url = f"{self.base_url}/getMe"
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            
            result = response.json()
            if result.get('ok'):
                return result.get('result'), None
            else:
                return None, f"Telegram API error: {result.get('description')}"
                
        except requests.exceptions.RequestException as e:
            return None, f"Request error: {e}"
        except Exception as e:
            return None, f"Unexpected error: {e}" 