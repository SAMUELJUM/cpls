"""
Management command: check_retention
------------------------------------
Scans every StudentMetric, recalculates current retention using
the Ebbinghaus decay model, and fires an in-app notification for
any student whose retention has dropped below RETENTION_THRESHOLD.

Usage:
    python manage.py check_retention
    python manage.py check_retention --dry-run      # preview without saving
    python manage.py check_retention --course 3     # limit to one course

Schedule this via cron or Windows Task Scheduler to run daily, e.g.:
    # cron (Linux/Mac) — runs at 08:00 every day
    0 8 * * * /path/to/.venv/bin/python /path/to/manage.py check_retention

    # Windows Task Scheduler — run daily at 08:00
    Program: C:\\path\\to\\.venv\\Scripts\\python.exe
    Arguments: C:\\path\\to\\manage.py check_retention
"""

from django.core.management.base import BaseCommand
from django.conf import settings
from django.utils import timezone

from analytics.models import StudentMetric, CourseRetentionSummary
from notifications.models import Notification, send_retention_alert


class Command(BaseCommand):
    help = 'Check all student retention scores and send alerts where needed.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would happen without creating notifications.',
        )
        parser.add_argument(
            '--course',
            type=int,
            default=None,
            help='Limit check to a specific course ID.',
        )

    def handle(self, *args, **options):
        dry_run   = options['dry_run']
        course_id = options['course']

        self.stdout.write(self.style.MIGRATE_HEADING(
            f"\n{'[DRY RUN] ' if dry_run else ''}Checking student retention scores..."
        ))

        metrics = StudentMetric.objects.select_related(
            'student', 'topic', 'topic__course'
        )
        if course_id:
            metrics = metrics.filter(topic__course_id=course_id)

        # Only check metrics that have been calculated at least once
        metrics = metrics.exclude(current_retention_probability=None)

        total      = metrics.count()
        alerted    = 0
        skipped    = 0
        refreshed  = 0

        self.stdout.write(f"  Found {total} metric record(s) to check.\n")

        recent_cutoff = timezone.now() - timezone.timedelta(hours=24)

        for metric in metrics:
            # Refresh the decay calculation with the current timestamp
            old_score = metric.current_retention_probability
            metric.refresh_retention()
            refreshed += 1

            new_score = metric.current_retention_probability
            threshold = settings.RETENTION_THRESHOLD

            student = metric.student
            topic   = metric.topic

            if not metric.needs_reminder():
                continue

            # Check for a recent alert to avoid spamming
            already_sent = Notification.objects.filter(
                user=student,
                notification_type='RETENTION',
                topic=topic,
                created_at__gte=recent_cutoff,
            ).exists()

            if already_sent:
                skipped += 1
                self.stdout.write(
                    f"  SKIP  {student.get_full_name():<25} | "
                    f"{topic.title[:30]:<30} | "
                    f"{round(new_score * 100)}% — alert already sent today"
                )
                continue

            pct = round(new_score * 100)
            self.stdout.write(
                self.style.WARNING(
                    f"  ALERT {student.get_full_name():<25} | "
                    f"{topic.title[:30]:<30} | "
                    f"{pct}% < {round(threshold * 100)}%"
                )
            )

            if not dry_run:
                send_retention_alert(
                    user=student,
                    topic=topic,
                    retention_score=new_score,
                    channel='IN_APP',
                )
                alerted += 1

        # Summary
        self.stdout.write("\n" + "─" * 60)
        self.stdout.write(f"  Metrics refreshed : {refreshed}")
        self.stdout.write(f"  Alerts sent       : {alerted if not dry_run else '(dry run)'}")
        self.stdout.write(f"  Skipped (24h rule): {skipped}")
        self.stdout.write(self.style.SUCCESS(
            f"\n{'[DRY RUN] ' if dry_run else ''}Done.\n"
        ))