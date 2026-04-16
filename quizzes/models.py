from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone


class Quiz(models.Model):
    QUESTION_TYPES = (
        ('MCQ', 'Multiple Choice'),
        ('SHORT_ANSWER', 'Short Answer'),
        ('MIXED', 'Mixed'),
    )

    topic = models.ForeignKey('courses.Topic', on_delete=models.CASCADE, related_name='quizzes')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    time_limit = models.IntegerField(default=20, help_text="Time limit in minutes")
    pass_threshold = models.FloatField(default=60.0, validators=[MinValueValidator(0.0), MaxValueValidator(100.0)])
    question_type = models.CharField(max_length=20, choices=QUESTION_TYPES, default='MCQ')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.topic.course.code} - {self.topic.title}: {self.title}"

    def total_marks(self):
        return self.questions.aggregate(total=models.Sum('marks'))['total'] or 0


class Question(models.Model):
    QUESTION_TYPES = (
        ('MCQ', 'Multiple Choice'),
        ('SHORT_ANSWER', 'Short Answer'),
    )

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name='questions')
    text = models.TextField()
    question_type = models.CharField(max_length=20, choices=QUESTION_TYPES, default='MCQ')
    marks = models.IntegerField(default=1)

    # For MCQ
    option_a = models.CharField(max_length=200, blank=True)
    option_b = models.CharField(max_length=200, blank=True)
    option_c = models.CharField(max_length=200, blank=True)
    option_d = models.CharField(max_length=200, blank=True)
    correct_answer = models.CharField(max_length=10, blank=True,
                                      help_text="For MCQ: A, B, C, or D. For Short Answer: the expected answer text")

    # For Short Answer
    case_sensitive = models.BooleanField(default=False)
    allow_fuzzy_match = models.BooleanField(default=True, help_text="Allow approximate matching for short answers")
    keywords = models.TextField(blank=True, help_text="Comma-separated keywords for partial credit")

    explanation = models.TextField(blank=True)
    order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"Q{self.order}: {self.text[:50]}..."

    def check_answer(self, student_answer):
        """
        Check if student's answer is correct and return score
        """
        if self.question_type == 'MCQ':
            return self._check_mcq(student_answer)
        else:
            return self._check_short_answer(student_answer)

    def _check_mcq(self, student_answer):
        """Check MCQ answer (exact match)"""
        if student_answer and student_answer.upper() == self.correct_answer.upper():
            return {
                'is_correct': True,
                'score': self.marks,
                'feedback': 'Correct!',
                'correct_answer': self.correct_answer
            }
        else:
            return {
                'is_correct': False,
                'score': 0,
                'feedback': f'Incorrect. The correct answer was {self.correct_answer}.',
                'correct_answer': self.correct_answer
            }

    def _check_short_answer(self, student_answer):
        """Check short answer with various matching strategies"""
        if not student_answer:
            return {
                'is_correct': False,
                'score': 0,
                'feedback': 'No answer provided.',
                'correct_answer': self.correct_answer
            }

        # Prepare answers for comparison
        correct = self.correct_answer.strip()
        student = student_answer.strip()

        if not self.case_sensitive:
            correct = correct.lower()
            student = student.lower()

        # Exact match
        if student == correct:
            return {
                'is_correct': True,
                'score': self.marks,
                'feedback': 'Correct! Excellent answer.',
                'correct_answer': self.correct_answer
            }

        # Check for keywords (partial credit)
        if self.keywords:
            keyword_list = [k.strip().lower() for k in self.keywords.split(',') if k.strip()]
            matched_keywords = sum(1 for keyword in keyword_list if keyword in student.lower())

            if matched_keywords > 0:
                # Award partial credit based on keyword matches
                partial_score = (matched_keywords / len(keyword_list)) * self.marks
                return {
                    'is_correct': False,
                    'score': round(partial_score, 1),
                    'feedback': f'Partially correct. You mentioned {matched_keywords} of {len(keyword_list)} key points.',
                    'correct_answer': self.correct_answer
                }

        # Fuzzy matching (optional)
        if self.allow_fuzzy_match:
            from difflib import SequenceMatcher
            similarity = SequenceMatcher(None, student, correct).ratio()

            if similarity > 0.8:  # 80% similar
                return {
                    'is_correct': True,
                    'score': self.marks,
                    'feedback': 'Close enough! Your answer was very similar to the expected answer.',
                    'correct_answer': self.correct_answer
                }
            elif similarity > 0.5:
                partial_score = similarity * self.marks
                return {
                    'is_correct': False,
                    'score': round(partial_score, 1),
                    'feedback': f'Partially correct. Your answer was {similarity:.0%} similar to the expected answer.',
                    'correct_answer': self.correct_answer
                }

        return {
            'is_correct': False,
            'score': 0,
            'feedback': f'Incorrect. The expected answer was: {self.correct_answer}',
            'correct_answer': self.correct_answer
        }


class QuizAttempt(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='quiz_attempts')
    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name='attempts')
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    score = models.FloatField(default=0.0)
    percentage = models.FloatField(default=0.0)
    passed = models.BooleanField(default=False)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.student.get_full_name()} - {self.quiz.title}: {self.percentage}%"

    def calculate_score(self):
        """Calculate total score from all answers"""
        total_earned = self.answers.aggregate(total=models.Sum('marks_earned'))['total'] or 0
        total_possible = self.quiz.total_marks()

        self.score = total_earned
        if total_possible > 0:
            self.percentage = (total_earned / total_possible) * 100
            self.passed = self.percentage >= self.quiz.pass_threshold

        self.completed_at = timezone.now()
        self.save()

        # Update retention score based on performance
        self.update_retention_score()

        return self.percentage

    def update_retention_score(self):
        """Update or create retention score based on quiz performance"""
        from courses.models import RetentionScore

        retention, created = RetentionScore.objects.get_or_create(
            student=self.student,
            topic=self.quiz.topic,
            defaults={'score': self.percentage, 'last_quiz_score': self.percentage}
        )

        if not created:
            # Update existing retention score
            retention.update_score(self.percentage, self.completed_at)

        return retention


class StudentAnswer(models.Model):
    attempt = models.ForeignKey(QuizAttempt, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    answer_text = models.TextField()
    is_correct = models.BooleanField(default=False)
    marks_earned = models.FloatField(default=0.0)
    feedback = models.TextField(blank=True)
    answered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['attempt', 'question']

    def __str__(self):
        return f"Answer to Q{self.question.order}"