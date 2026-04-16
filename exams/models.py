from django.db import models
from django.conf import settings
from courses.models import Course


class Exam(models.Model):
    course = models.OneToOneField(
        Course,
        on_delete=models.CASCADE,
        related_name='exam'
    )
    pass_threshold = models.PositiveIntegerField(default=60)
    time_limit = models.PositiveIntegerField(default=3600)  # seconds

    def __str__(self):
        return f"Exam — {self.course.code}"


class ExamQuestion(models.Model):
    class Type(models.TextChoices):
        MCQ = 'mcq', 'Multiple Choice'
        SHORT = 'short', 'Short Answer'

    exam = models.ForeignKey(
        Exam,
        on_delete=models.CASCADE,
        related_name='questions'
    )
    text = models.TextField()
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.MCQ)
    option_a = models.CharField(max_length=300, blank=True)
    option_b = models.CharField(max_length=300, blank=True)
    option_c = models.CharField(max_length=300, blank=True)
    option_d = models.CharField(max_length=300, blank=True)
    correct_answer = models.CharField(max_length=300)
    order = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['order']


class ExamAttempt(models.Model):
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='exam_attempts'
    )
    exam = models.ForeignKey(
        Exam,
        on_delete=models.CASCADE,
        related_name='attempts'
    )
    score = models.FloatField(default=0)
    passed = models.BooleanField(default=False)
    attempted_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.student.email} — {self.exam.course.code} — {self.score}%"