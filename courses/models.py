from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator


class Course(models.Model):
    title = models.CharField(max_length=200)
    description = models.TextField()
    code = models.CharField(max_length=20, unique=True)
    lecturer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        limit_choices_to={'role': 'LECTURER'},
        related_name='courses'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Level(models.TextChoices):
        CERTIFICATE = 'CERTIFICATE', 'Certificate'
        DIPLOMA = 'DIPLOMA', 'Diploma'
        DEGREE = 'DEGREE', 'Degree'
        MASTERS = 'MASTERS', 'Masters'

    level = models.CharField(
        max_length=15,
        choices=Level.choices,
        default=Level.DEGREE
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.code}: {self.title}"

    # ── Aliases so templates can use both course.name and course.title ──
    @property
    def name(self):
        return self.title

    # ── Used in browse_courses.html ──
    @property
    def enrolled_count(self):
        return self.enrollments.count()

    def is_enrolled(self, user):
        return self.enrollments.filter(student=user).exists()


class Topic(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='topics')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    order_index = models.PositiveIntegerField()
    pass_threshold = models.FloatField(
        default=70.0,
        validators=[MinValueValidator(0.0), MaxValueValidator(100.0)]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['order_index']
        unique_together = ['course', 'order_index']

    def __str__(self):
        return f"{self.course.code} - Topic {self.order_index}: {self.title}"

    # ── Alias so templates can use topic.order alongside topic.order_index ──
    @property
    def order(self):
        return self.order_index


class Note(models.Model):
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE, related_name='notes')
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to='course_notes/%Y/%m/%d/')
    description = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    # Add these fields if they don't exist
    is_published = models.BooleanField(default=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    is_published = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.topic.title} - {self.title}"

    @property
    def file_type(self):
        return self.file.name.split('.')[-1].lower()

    @property
    def file_size(self):
        try:
            size = self.file.size
            if size < 1024 * 1024:
                return f"{size // 1024} KB"
            return f"{size / (1024 * 1024):.1f} MB"
        except Exception:
            return "Unknown"


class Enrollment(models.Model):
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        limit_choices_to={'role': 'STUDENT'},
        related_name='enrollments'
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='enrollments'
    )
    enrolled_at = models.DateTimeField(auto_now_add=True)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ['student', 'course']

    def __str__(self):
        return f"{self.student.get_full_name()} - {self.course.code}"


class TopicProgress(models.Model):
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='topic_progress'
    )
    topic = models.ForeignKey(
        Topic,
        on_delete=models.CASCADE,
        related_name='progress'
    )
    is_unlocked = models.BooleanField(default=False)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ['student', 'topic']

    def __str__(self):
        return f"{self.student.get_full_name()} - {self.topic.title}"


class RetentionScore(models.Model):
    """
    Tracks student retention scores for topics over time.
    Used by the predictive analytics engine to monitor knowledge decay.
    """
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        limit_choices_to={'role': 'STUDENT'},
        related_name='retention_scores'
    )
    topic = models.ForeignKey(
        Topic,
        on_delete=models.CASCADE,
        related_name='retention_scores'
    )
    score = models.FloatField(
        default=100.0,
        validators=[MinValueValidator(0.0), MaxValueValidator(100.0)]
    )
    predicted_score = models.FloatField(
        default=100.0,
        validators=[MinValueValidator(0.0), MaxValueValidator(100.0)]
    )
    last_quiz_score = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(100.0)]
    )
    last_quiz_date = models.DateTimeField(null=True, blank=True)
    last_review_date = models.DateTimeField(auto_now=True)
    next_review_date = models.DateTimeField(null=True, blank=True)
    days_since_review = models.IntegerField(default=0)
    review_count = models.IntegerField(default=0)

    # For tracking retention decay curve
    decay_rate = models.FloatField(
        default=0.1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)]
    )
    half_life_days = models.FloatField(default=7.0)  # Days until retention drops to 50%

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-score', 'next_review_date']
        unique_together = ['student', 'topic']
        indexes = [
            models.Index(fields=['student', 'score']),
            models.Index(fields=['next_review_date']),
        ]

    def __str__(self):
        return f"{self.student.get_full_name()} - {self.topic.title}: {self.score}%"

    def update_score(self, quiz_score, quiz_date):
        """
        Update retention score based on new quiz attempt
        """
        self.last_quiz_score = quiz_score
        self.last_quiz_date = quiz_date
        self.review_count += 1

        # Calculate new retention score based on quiz performance
        # This is a simplified formula - you can make it more sophisticated
        if quiz_score >= self.topic.pass_threshold:
            # Successful recall strengthens memory
            self.score = min(100, self.score + (quiz_score - self.topic.pass_threshold) * 0.5)
            self.decay_rate = max(0.05, self.decay_rate * 0.9)  # Slower decay after success
        else:
            # Poor recall indicates weak memory
            self.score = max(0, self.score - (self.topic.pass_threshold - quiz_score) * 0.3)
            self.decay_rate = min(0.3, self.decay_rate * 1.2)  # Faster decay after failure

        self.predicted_score = self.score
        self.calculate_next_review()
        self.save()

    def calculate_next_review(self):
        """
        Calculate when the student should next review this topic
        Based on spaced repetition principles
        """
        from django.utils import timezone
        from datetime import timedelta

        # Base intervals increase with successful reviews
        base_intervals = [1, 3, 7, 14, 30, 60, 90]  # days
        interval_index = min(self.review_count, len(base_intervals) - 1)
        base_days = base_intervals[interval_index]

        # Adjust based on current retention score
        if self.score < 60:
            # Low retention - review sooner
            multiplier = 0.5
        elif self.score < 75:
            # Medium retention - normal interval
            multiplier = 1.0
        else:
            # High retention - can wait longer
            multiplier = 1.5

        review_days = int(base_days * multiplier)
        self.next_review_date = timezone.now() + timedelta(days=review_days)

        # Update half-life based on interval
        self.half_life_days = review_days * 0.7

    def is_due_for_review(self):
        """
        Check if this topic needs review based on retention score and next review date
        """
        from django.utils import timezone

        if self.score < 60:  # Critical - needs immediate review
            return True
        if self.next_review_date and self.next_review_date <= timezone.now():
            return True
        return False

    def get_status(self):
        """
        Get the retention status category
        """
        if self.score >= 75:
            return 'good'
        elif self.score >= 60:
            return 'at_risk'
        else:
            return 'critical'

    @classmethod
    def get_or_create_for_student(cls, student, topic):
        """
        Get existing retention score or create a new one
        """
        try:
            return cls.objects.get(student=student, topic=topic)
        except cls.DoesNotExist:
            return cls.objects.create(
                student=student,
                topic=topic,
                score=100.0,
                predicted_score=100.0,
                next_review_date=None
            )

    @classmethod
    def get_student_summary(cls, student):
        """
        Get summary statistics for a student's retention scores
        """
        scores = cls.objects.filter(student=student)

        return {
            'total_topics': scores.count(),
            'avg_retention': scores.aggregate(models.Avg('score'))['score__avg'] or 0,
            'topics_good': scores.filter(score__gte=75).count(),
            'topics_at_risk': scores.filter(score__gte=60, score__lt=75).count(),
            'topics_critical': scores.filter(score__lt=60).count(),
            'due_for_review': scores.filter(
                models.Q(score__lt=60) |
                models.Q(next_review_date__lte=models.functions.Now())
            ).count(),
        }

    @classmethod
    def get_course_analytics(cls, course):
        """
        Get analytics for all students in a course
        Used by lecturers to monitor class-wide retention
        """
        from django.db.models import Avg, Count, Q

        return cls.objects.filter(
            topic__course=course
        ).aggregate(
            avg_retention=Avg('score'),
            total_students=Count('student', distinct=True),
            at_risk_count=Count('id', filter=Q(score__lt=60)),
            needs_review=Count('id', filter=Q(
                Q(score__lt=60) |
                Q(next_review_date__lte=models.functions.Now())
            ))
        )

    @classmethod
    def get_at_risk_students(cls, course, threshold=60):
        """
        Get students with retention scores below threshold
        """
        from django.db.models import Avg

        return cls.objects.filter(
            topic__course=course,
            score__lt=threshold
        ).values(
            'student__id',
            'student__first_name',
            'student__last_name',
            'student__email'
        ).annotate(
            avg_retention=Avg('score')
        ).order_by('avg_retention')