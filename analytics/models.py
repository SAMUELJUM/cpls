from django.db import models
from django.conf import settings
import math


class StudentMetric(models.Model):
    """
    Stores per-student per-topic behavioural metrics and Ebbinghaus
    retention probability.

    Ebbinghaus forgetting curve:
        R(t) = e^(-t / S)
    where:
        R = retention probability (0â€“1)
        t = time since last study (days)
        S = memory stability (higher = slower decay)

    Memory stability S is derived from four behavioural signals:
        study_time_minutes  â€“ more time studied â†’ better encoding
        attempts_count      â€“ more attempts â†’ stronger consolidation
        error_rate          â€“ higher error rate â†’ weaker memory
        response_speed      â€“ faster answers â†’ stronger recall

    The base decay rate and signal weights come from settings.py.
    """

    student  = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='metrics')
    topic    = models.ForeignKey('courses.Topic', on_delete=models.CASCADE, related_name='metrics')

    # â”€â”€ Behavioural inputs â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    study_time_minutes = models.FloatField(default=0)   # cumulative minutes studied
    attempts_count     = models.PositiveIntegerField(default=0)  # total quiz attempts
    error_rate         = models.FloatField(default=0)   # 0.0 (perfect) â€“ 1.0 (all wrong)
    response_speed     = models.FloatField(default=60)  # avg seconds per question

    # â”€â”€ Ebbinghaus outputs â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    initial_retention_probability  = models.FloatField(default=1.0)  # R at time of study
    current_retention_probability  = models.FloatField(default=1.0)  # R now
    decay_constant                 = models.FloatField(default=1.0)  # S (stability)

    # â”€â”€ Timestamps â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    last_studied    = models.DateTimeField(auto_now=True)
    last_calculated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['student', 'topic']
        verbose_name = 'Student Metric'

    def __str__(self):
        return f"{self.student} | {self.topic} | {self.retention_percent}%"

    # â”€â”€ Ebbinghaus calculations â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def calculate_initial_retention(self):
        """
        Initial retention R0 based on behavioural quality of the study
        session. Ranges from ~0.5 (very poor) to 1.0 (perfect).

        Formula:
            R0 = 0.5 + 0.5 * quality_score
        where quality_score is a weighted composite of the four signals.
        """
        weights = getattr(settings, 'WEIGHTS', {
            'study_time': 0.30,
            'attempts':   0.20,
            'error_rate': 0.35,
            'response_speed': 0.15,
        })

        # Normalise each signal to [0, 1] where 1 = best
        study_score   = min(self.study_time_minutes / 60.0, 1.0)          # cap at 60 min
        attempt_score = min((self.attempts_count - 1) / 4.0, 1.0)         # 5+ attempts = 1.0
        error_score   = 1.0 - self.error_rate                              # 0 errors = 1.0
        speed_score   = min(self.response_speed / 120.0, 1.0)             # 2 min/Q = 1.0

        quality = (
            weights['study_time']    * study_score   +
            weights['attempts']      * attempt_score +
            weights['error_rate']    * error_score   +
            weights['response_speed']* speed_score
        )
        return 0.5 + 0.5 * quality

    def calculate_decay_constant(self):
        """
        Memory stability S â€” how many days until retention halves.
        Better performance = larger S = slower decay.

        Base: from settings.BASE_DECAY_RATE (default 0.1/day)
        Modifier: error_rate and attempts adjust the base rate.
        S = 1 / effective_decay_rate
        """
        base = getattr(settings, 'BASE_DECAY_RATE', 0.1)

        # High error rate worsens decay (faster forgetting)
        error_modifier = 1.0 + self.error_rate           # 1.0â€“2.0

        # More attempts improve stability (slower forgetting)
        attempt_modifier = 1.0 / max(self.attempts_count, 1)  # 1.0â€“0.2

        effective_rate = base * error_modifier * attempt_modifier
        return 1.0 / max(effective_rate, 0.001)

    def calculate_current_retention(self):
        """
        R(t) = R0 * e^(-t / S)
        where t = days since last_studied.
        """
        from django.utils import timezone
        now = timezone.now()
        delta_days = (now - self.last_studied).total_seconds() / 86400.0
        r0 = self.initial_retention_probability
        s  = self.decay_constant
        return r0 * math.exp(-delta_days / s)

    def refresh_retention(self):
        """Recalculate all retention values and save."""
        self.initial_retention_probability = self.calculate_initial_retention()
        self.decay_constant                = self.calculate_decay_constant()
        self.current_retention_probability = self.calculate_current_retention()
        self.save(update_fields=[
            'initial_retention_probability',
            'current_retention_probability',
            'decay_constant',
            'last_calculated',
        ])

    def days_until_threshold(self, threshold=None):
        """
        How many days from NOW until R(t) drops to `threshold`.
        Uses: t = -S * ln(threshold / R0)
        Returns None if already below threshold.
        """
        if threshold is None:
            threshold = getattr(settings, 'RETENTION_THRESHOLD', 0.60)
        r0 = self.initial_retention_probability
        s  = self.decay_constant
        if r0 <= threshold:
            return 0
        try:
            days = -s * math.log(threshold / r0)
            # Subtract days already elapsed
            from django.utils import timezone
            elapsed = (timezone.now() - self.last_studied).total_seconds() / 86400.0
            remaining = days - elapsed
            return max(0, remaining)
        except (ValueError, ZeroDivisionError):
            return None

    def needs_reminder(self):
        """True if current retention is below the threshold."""
        threshold = getattr(settings, 'RETENTION_THRESHOLD', 0.60)
        return self.current_retention_probability < threshold

    # â”€â”€ Properties â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    @property
    def retention_percent(self):
        return round(self.current_retention_probability * 100)

    @property
    def retention_status(self):
        r = self.current_retention_probability
        if r >= 0.75:
            return 'good'
        elif r >= 0.60:
            return 'warning'
        return 'critical'


class StudySession(models.Model):
    student        = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    topic          = models.ForeignKey('courses.Topic', on_delete=models.CASCADE)
    start_time     = models.DateTimeField()
    end_time       = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.FloatField(default=0)

    class Meta:
        ordering = ['-start_time']

    @property
    def is_active(self):
        return self.end_time is None


class CourseRetentionSummary(models.Model):
    student      = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    course       = models.ForeignKey('courses.Course', on_delete=models.CASCADE)
    avg_retention  = models.FloatField(default=0)
    topics_at_risk = models.IntegerField(default=0)
    last_updated   = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['student', 'course']

    @property
    def avg_retention_percent(self):
        return round(self.avg_retention * 100)

    @property
    def is_at_risk(self):
        return self.avg_retention < getattr(settings, 'RETENTION_THRESHOLD', 0.60)
