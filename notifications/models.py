from django.db import models
from django.conf import settings
from django.utils import timezone
from courses.models import Topic, Course


class Notification(models.Model):

    class NotificationType(models.TextChoices):
        RETENTION_REMINDER = 'RETENTION', 'Retention Reminder'
        QUIZ_REMINDER      = 'QUIZ',      'Quiz Reminder'
        EXAM_REMINDER      = 'EXAM',      'Exam Reminder'
        ACHIEVEMENT        = 'ACHIEVEMENT','Achievement'
        SYSTEM             = 'SYSTEM',    'System Message'

    class NotificationChannel(models.TextChoices):
        SMS    = 'SMS',    'SMS'
        EMAIL  = 'EMAIL',  'Email'
        IN_APP = 'IN_APP', 'In-App'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications'
    )
    notification_type = models.CharField(
        max_length=20,
        choices=NotificationType.choices
    )
    channel = models.CharField(
        max_length=10,
        choices=NotificationChannel.choices,
        default=NotificationChannel.IN_APP
    )

    # Optional links to context objects
    topic = models.ForeignKey(
        Topic,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='notifications'
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='notifications'
    )

    title = models.CharField(max_length=200)
    message = models.TextField()
    retention_value = models.FloatField(null=True, blank=True)  # snapshot at time of alert

    is_sent = models.BooleanField(default=False)
    is_read = models.BooleanField(default=False)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.get_full_name()} — {self.title[:50]}"

    # ── Instance methods ──────────────────────────────────────────────

    def mark_as_read(self):
        """Mark this notification as read."""
        if not self.is_read:
            self.is_read = True
            self.save(update_fields=['is_read'])

    def mark_as_sent(self):
        """Mark this notification as sent and record the timestamp."""
        if not self.is_sent:
            self.is_sent = True
            self.sent_at = timezone.now()
            self.save(update_fields=['is_sent', 'sent_at'])

    # ── Template-friendly properties ─────────────────────────────────

    @property
    def icon_class(self):
        """Bootstrap icon class based on notification type."""
        return {
            'RETENTION':   'bi-exclamation-triangle',
            'QUIZ':        'bi-patch-question',
            'EXAM':        'bi-file-earmark-check',
            'ACHIEVEMENT': 'bi-trophy',
            'SYSTEM':      'bi-info-circle',
        }.get(self.notification_type, 'bi-bell')

    @property
    def badge_class(self):
        """CSS colour class based on notification type."""
        return {
            'RETENTION':   'ni-warn',
            'QUIZ':        'ni-sms',
            'EXAM':        'ni-sms',
            'ACHIEVEMENT': 'ni-success',
            'SYSTEM':      'ni-email',
        }.get(self.notification_type, 'ni-email')

    @property
    def channel_label(self):
        """Human-readable channel string for display."""
        return {
            'SMS':    'SMS sent',
            'EMAIL':  'Email sent',
            'IN_APP': 'In-app',
        }.get(self.channel, self.channel)

    @property
    def retention_percent(self):
        """Return retention_value as a 0–100 integer for templates."""
        if self.retention_value is None:
            return None
        return round(self.retention_value * 100)


# ── Factory helpers ───────────────────────────────────────────────────
# Use these in views/signals instead of calling Notification.objects.create()
# directly — keeps notification creation consistent across the codebase.

def send_retention_alert(user, topic, retention_score, channel='IN_APP'):
    """
    Create and return a retention-drop notification.
    Call this when StudentMetric.needs_reminder() returns True.
    """
    pct = round(retention_score * 100)
    notif = Notification.objects.create(
        user=user,
        notification_type=Notification.NotificationType.RETENTION_REMINDER,
        channel=channel,
        topic=topic,
        course=topic.course,
        title=f'Retention dropped below {settings.RETENTION_THRESHOLD * 100:.0f}%',
        message=(
            f'Your retention for "{topic.title}" is now at {pct}%, '
            f'which is below the {settings.RETENTION_THRESHOLD * 100:.0f}% threshold. '
            f'Review your notes to prevent further decay.'
        ),
        retention_value=retention_score,
    )
    notif.mark_as_sent()
    return notif


def send_quiz_reminder(user, topic):
    """Create a quiz reminder notification."""
    notif = Notification.objects.create(
        user=user,
        notification_type=Notification.NotificationType.QUIZ_REMINDER,
        channel=Notification.NotificationChannel.IN_APP,
        topic=topic,
        course=topic.course,
        title=f'Quiz reminder — {topic.title}',
        message=f'You have a pending quiz for "{topic.title}". Complete it to unlock the next topic.',
    )
    notif.mark_as_sent()
    return notif


def send_exam_reminder(user, course):
    """Create an exam-ready notification."""
    notif = Notification.objects.create(
        user=user,
        notification_type=Notification.NotificationType.EXAM_REMINDER,
        channel=Notification.NotificationChannel.IN_APP,
        course=course,
        title=f'Final exam available — {course.code}',
        message=(
            f'You have completed all topics in "{course.title}". '
            f'You are now eligible to take the final exam.'
        ),
    )
    notif.mark_as_sent()
    return notif