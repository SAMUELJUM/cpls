from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import models
from django.db.models import Avg, Count, Q
from django.utils import timezone
from functools import wraps
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from courses.models import Course, Enrollment, TopicProgress, Topic, Note
from quizzes.models import Quiz, Question, QuizAttempt
from analytics.models import StudentMetric, CourseRetentionSummary
from notifications.models import Notification
from django.conf import settings


# ─────────────────────────────────────────
# Role-based access decorators
# ─────────────────────────────────────────

def lecturer_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        if request.user.role != 'LECTURER':
            messages.error(request, 'This area is for lecturers only.')
            return redirect('dashboard:student_home')
        return view_func(request, *args, **kwargs)
    return wrapper


def student_required(view_func):
    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        if request.user.role != 'STUDENT':
            messages.error(request, 'This area is for students only.')
            return redirect('dashboard:lecturer_home')
        return view_func(request, *args, **kwargs)
    return wrapper


# ─────────────────────────────────────────
# Shared home — routes by role
# ─────────────────────────────────────────

def home(request):
    if request.user.is_authenticated:
        if request.user.is_superuser or request.user.is_staff:
            return redirect('admin_panel:home')
        if request.user.role == 'LECTURER':
            return redirect('dashboard:lecturer_home')
        return redirect('dashboard:student_home')
    return render(request, 'dashboard/home.html')




# ─────────────────────────────────────────
# Admin views
# ─────────────────────────────────────────

def admin_required(view_func):
    """Decorator: only superusers/staff can access."""
    from functools import wraps
    @wraps(view_func)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not (request.user.is_superuser or request.user.is_staff):
            messages.error(request, 'Admin access required.')
            return redirect('dashboard:home')
        return view_func(request, *args, **kwargs)
    return wrapper


@admin_required
def admin_home(request):
    from accounts.models import User
    from exams.models import ExamAttempt

    total_users     = User.objects.count()
    total_students  = User.objects.filter(role='STUDENT').count()
    total_lecturers = User.objects.filter(role='LECTURER').count()
    total_courses   = Course.objects.count()
    active_courses  = Course.objects.filter(is_active=True).count()
    total_enrollments = Enrollment.objects.count()
    total_quiz_attempts = QuizAttempt.objects.count()
    total_exam_attempts = ExamAttempt.objects.count()

    recent_users = User.objects.order_by('-date_joined')[:8]
    recent_courses = Course.objects.select_related('lecturer').order_by('-id')[:6]

    context = {
        'total_users': total_users,
        'total_students': total_students,
        'total_lecturers': total_lecturers,
        'total_courses': total_courses,
        'active_courses': active_courses,
        'total_enrollments': total_enrollments,
        'total_quiz_attempts': total_quiz_attempts,
        'total_exam_attempts': total_exam_attempts,
        'recent_users': recent_users,
        'recent_courses': recent_courses,
    }
    return render(request, 'dashboard/admin/home.html', context)


@admin_required
def admin_users(request):
    from accounts.models import User
    role_filter = request.GET.get('role', '')
    search = request.GET.get('q', '')

    users = User.objects.all().order_by('-date_joined')
    if role_filter:
        users = users.filter(role=role_filter)
    if search:
        users = users.filter(
            models.Q(first_name__icontains=search) |
            models.Q(last_name__icontains=search) |
            models.Q(email__icontains=search)
        )

    context = {
        'users': users,
        'role_filter': role_filter,
        'search': search,
        'total': users.count(),
    }
    return render(request, 'dashboard/admin/users.html', context)


@admin_required
def admin_user_toggle(request, pk):
    from accounts.models import User
    if request.method == 'POST':
        user = get_object_or_404(User, pk=pk)
        user.is_active = not user.is_active
        user.save()
        status = 'activated' if user.is_active else 'deactivated'
        messages.success(request, f'User {user.get_full_name() or user.email} {status}.')
    return redirect('dashboard:admin_users')


@admin_required
def admin_user_role(request, pk):
    from accounts.models import User
    if request.method == 'POST':
        user = get_object_or_404(User, pk=pk)
        new_role = request.POST.get('role')
        if new_role in ('STUDENT', 'LECTURER'):
            user.role = new_role
            user.save()
            messages.success(request, f'Role updated to {new_role} for {user.get_full_name() or user.email}.')
        else:
            messages.error(request, 'Invalid role.')
    return redirect('dashboard:admin_users')


@admin_required
def admin_courses(request):
    search = request.GET.get('q', '')
    courses = Course.objects.select_related('lecturer').prefetch_related('enrollments', 'topics').order_by('-id')
    if search:
        courses = courses.filter(
            models.Q(title__icontains=search) |
            models.Q(code__icontains=search) |
            models.Q(lecturer__first_name__icontains=search) |
            models.Q(lecturer__last_name__icontains=search)
        )
    context = {'courses': courses, 'search': search, 'total': courses.count()}
    return render(request, 'dashboard/admin/courses.html', context)


@admin_required
def admin_course_toggle(request, pk):
    if request.method == 'POST':
        course = get_object_or_404(Course, pk=pk)
        course.is_active = not course.is_active
        course.save()
        status = 'activated' if course.is_active else 'deactivated'
        messages.success(request, f'Course "{course.title}" {status}.')
    return redirect('dashboard:admin_courses')

# ─────────────────────────────────────────
# Lecturer views
# ─────────────────────────────────────────

@lecturer_required
def lecturer_home(request):
    user = request.user
    courses = Course.objects.filter(lecturer=user).prefetch_related('topics', 'enrollments')

    total_students = Enrollment.objects.filter(
        course__lecturer=user
    ).values('student').distinct().count()

    avg_retention_data = StudentMetric.objects.filter(
        topic__course__lecturer=user
    ).aggregate(avg=Avg('current_retention_probability'))
    avg_retention = round((avg_retention_data['avg'] or 0) * 100)

    at_risk_count = StudentMetric.objects.filter(
        topic__course__lecturer=user,
        current_retention_probability__lt=0.60
    ).values('student').distinct().count()

    context = {
        'user': user,
        'total_courses': courses.count(),
        'total_students': total_students,
        'avg_retention': avg_retention,
        'at_risk_count': at_risk_count,
        'courses': courses,
        'student_analytics': CourseRetentionSummary.objects.filter(
            course__lecturer=user
        ).select_related('student', 'course').order_by('avg_retention')[:10],
    }
    return render(request, 'dashboard/lecturer_dashboard.html', context)


@lecturer_required
def lecturer_courses(request):
    courses = Course.objects.filter(
        lecturer=request.user
    ).prefetch_related('topics', 'enrollments')
    context = {'courses': courses}
    return render(request, 'dashboard/lecturer_courses.html', context)


@lecturer_required
def create_course(request):
    if request.method == 'POST':
        title = request.POST.get('name', '').strip()
        code = request.POST.get('code', '').strip().upper()
        description = request.POST.get('description', '').strip()
        topic_titles = [t.strip() for t in request.POST.getlist('topics[]') if t.strip()]

        errors = []
        if not title:
            errors.append('Course name is required.')
        if not code:
            errors.append('Course code is required.')
        elif Course.objects.filter(code=code).exists():
            errors.append(f'A course with code "{code}" already exists.')
        if not topic_titles:
            errors.append('Add at least one topic.')

        if errors:
            for error in errors:
                messages.error(request, error)
            return render(request, 'dashboard/create_course.html', {
                'courses': Course.objects.filter(lecturer=request.user),
                'course': None,
                'form_data': request.POST,
            })

        course = Course.objects.create(
            title=title,
            code=code,
            description=description,
            lecturer=request.user,
        )
        for idx, topic_title in enumerate(topic_titles, start=1):
            Topic.objects.create(course=course, title=topic_title, order_index=idx)

        messages.success(request, f'Course "{code}: {title}" created with {len(topic_titles)} topic(s)!')
        return redirect('dashboard:lecturer_home')

    courses = Course.objects.filter(lecturer=request.user)
    return render(request, 'dashboard/create_course.html', {'courses': courses, 'course': None})


@lecturer_required
def course_detail(request, pk):
    course = get_object_or_404(Course, pk=pk, lecturer=request.user)
    topics = course.topics.order_by('order_index')

    # Per-topic stats
    topics_data = []
    for topic in topics:
        quiz = Quiz.objects.filter(topic=topic, is_active=True).first()
        attempt_count = 0
        pass_rate = 0
        avg_score = 0
        if quiz:
            attempts = QuizAttempt.objects.filter(quiz=quiz)
            attempt_count = attempts.count()
            if attempt_count:
                passed = attempts.filter(passed=True).count()
                pass_rate = round(passed / attempt_count * 100)
                avg_score = round(attempts.aggregate(a=Avg('percentage'))['a'] or 0)
        topics_data.append({
            'topic': topic,
            'quiz': quiz,
            'attempt_count': attempt_count,
            'pass_rate': pass_rate,
            'avg_score': avg_score,
        })

    # Enrolled students
    enrollments = Enrollment.objects.filter(course=course).select_related('student')
    enrolled_count = enrollments.count()

    # Notes
    from courses.models import Note
    notes = Note.objects.filter(topic__course=course).select_related('topic').order_by('-uploaded_at')

    context = {
        'course': course,
        'topics_data': topics_data,
        'enrolled_count': enrolled_count,
        'notes': notes,
        'total_topics': topics.count(),
    }
    return render(request, 'dashboard/lecturer_course_detail.html', context)


@lecturer_required
def course_edit(request, pk):
    course = get_object_or_404(Course, pk=pk, lecturer=request.user)

    if request.method == 'POST':
        action = request.POST.get('action', 'save')

        # ── Delete course ─────────────────────────────────────────────
        if action == 'delete':
            title = course.title
            course.delete()
            messages.success(request, f'Course "{title}" deleted.')
            return redirect('dashboard:lecturer_courses')

        # ── Save edits ────────────────────────────────────────────────
        title       = request.POST.get('name', '').strip()
        code        = request.POST.get('code', '').strip().upper()
        description = request.POST.get('description', '').strip()

        errors = []
        if not title:       errors.append('Course name is required.')
        if not code:        errors.append('Course code is required.')
        elif Course.objects.filter(code=code).exclude(pk=pk).exists():
            errors.append(f'Course code "{code}" is already used by another course.')

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, 'dashboard/course_edit.html', {
                'course': course,
                'topics': course.topics.order_by('order_index'),
            })

        course.title       = title
        course.code        = code
        course.description = description
        course.save()

        # ── Handle topics ─────────────────────────────────────────────
        # Existing topics: update title or delete
        existing_ids = request.POST.getlist('existing_topic_ids[]')
        for topic_id in existing_ids:
            delete_flag  = request.POST.get(f'delete_topic_{topic_id}')
            topic_title  = request.POST.get(f'topic_title_{topic_id}', '').strip()
            try:
                topic = Topic.objects.get(pk=topic_id, course=course)
                if delete_flag:
                    topic.delete()
                elif topic_title:
                    topic.title = topic_title
                    topic.save()
            except Topic.DoesNotExist:
                pass

        # New topics appended at the end
        new_titles = [t.strip() for t in request.POST.getlist('new_topics[]') if t.strip()]
        current_max = course.topics.aggregate(m=models.Max('order_index'))['m'] or 0
        for idx, t_title in enumerate(new_titles, start=current_max + 1):
            Topic.objects.create(course=course, title=t_title, order_index=idx)

        # Re-sequence order_index so there are no gaps after deletions
        for i, topic in enumerate(course.topics.order_by('order_index'), start=1):
            if topic.order_index != i:
                topic.order_index = i
                topic.save(update_fields=['order_index'])

        messages.success(request, f'Course "{course.code}: {course.title}" updated successfully!')
        return redirect('dashboard:lecturer_courses')

    context = {
        'course': course,
        'topics': course.topics.order_by('order_index'),
    }
    return render(request, 'dashboard/course_edit.html', context)


@lecturer_required
def course_analytics(request, pk):
    course = get_object_or_404(Course, pk=pk, lecturer=request.user)
    student_analytics = CourseRetentionSummary.objects.filter(
        course=course
    ).select_related('student').order_by('avg_retention')
    context = {'course': course, 'student_analytics': student_analytics}
    return render(request, 'dashboard/retention_charts.html', context)


@lecturer_required
def quiz_builder(request):
    import re
    courses = Course.objects.filter(lecturer=request.user).prefetch_related('topics')

    if request.method == 'POST':
        action     = request.POST.get('action', 'save')
        course_id  = request.POST.get('course')
        topic_id   = request.POST.get('topic')
        title      = request.POST.get('title', '').strip()
        time_limit = request.POST.get('time_limit', 20)
        pass_mark  = request.POST.get('pass_mark', 60)
        question_type = request.POST.get('question_type', 'MCQ')

        if not topic_id:
            messages.error(request, 'Please select a topic.')
            return render(request, 'dashboard/quiz_builder.html', {'courses': courses})

        try:
            topic = Topic.objects.get(id=topic_id, course__lecturer=request.user)

            # ── Delete entire quiz ────────────────────────────────────
            if action == 'delete_quiz':
                quiz = Quiz.objects.filter(topic=topic).first()
                if quiz:
                    quiz.delete()
                    messages.success(request, f'Quiz for "{topic.title}" deleted.')
                else:
                    messages.warning(request, 'No quiz found to delete.')
                return redirect('dashboard:quiz_builder')

            q_type_val = question_type if question_type in ('MCQ', 'SHORT_ANSWER') else 'MCQ'
            quiz_title = title or f"{topic.title} Quiz"

            quiz, _ = Quiz.objects.get_or_create(
                topic=topic,
                defaults={
                    'title': quiz_title,
                    'pass_threshold': float(pass_mark) if pass_mark else 60.0,
                    'time_limit': int(time_limit) if time_limit else 20,
                    'question_type': q_type_val,
                    'created_by': request.user,
                    'is_active': True,
                }
            )
            quiz.title        = quiz_title
            quiz.pass_threshold = float(pass_mark) if pass_mark else 60.0
            quiz.time_limit   = int(time_limit) if time_limit else 20
            quiz.question_type = q_type_val
            quiz.save()

            # ── Delete individually flagged questions ─────────────────
            delete_ids = request.POST.getlist('delete_question_ids[]')
            if delete_ids:
                Question.objects.filter(id__in=delete_ids, quiz=quiz).delete()

            # ── Update existing questions ─────────────────────────────
            existing_data = {}
            for key, value in request.POST.items():
                m = re.match(r'existing\[(\d+)\]\[(\w+)\]', key)
                if m:
                    qid, field = m.groups()
                    if qid not in existing_data:
                        existing_data[qid] = {}
                    existing_data[qid][field] = value

            for qid, data in existing_data.items():
                if not data.get('text', '').strip():
                    continue
                try:
                    q = Question.objects.get(id=qid, quiz=quiz)
                    q.text           = data['text'].strip()
                    q.option_a       = data.get('opt_a', '')
                    q.option_b       = data.get('opt_b', '')
                    q.option_c       = data.get('opt_c', '')
                    q.option_d       = data.get('opt_d', '')
                    q.correct_answer = data.get('correct', data.get('model_answer', ''))
                    q.explanation    = data.get('explanation', '')
                    q.marks          = int(data.get('marks', 1))
                    q.save()
                except Question.DoesNotExist:
                    pass

            # ── Add new questions ─────────────────────────────────────
            new_data = {}
            for key, value in request.POST.items():
                m = re.match(r'questions\[(\d+)\]\[(\w+)\]', key)
                if m:
                    idx, field = m.groups()
                    if idx not in new_data:
                        new_data[idx] = {}
                    new_data[idx][field] = value

            max_order = quiz.questions.aggregate(m=models.Max('order'))['m'] or 0
            added = 0
            for idx in sorted(new_data.keys(), key=int):
                data = new_data[idx]
                if not data.get('text', '').strip():
                    continue
                max_order += 1
                Question.objects.create(
                    quiz=quiz,
                    text=data['text'].strip(),
                    question_type=q_type_val,
                    option_a=data.get('opt_a', ''),
                    option_b=data.get('opt_b', ''),
                    option_c=data.get('opt_c', ''),
                    option_d=data.get('opt_d', ''),
                    correct_answer=data.get('correct', data.get('model_answer', '')),
                    explanation=data.get('explanation', ''),
                    marks=int(data.get('marks', 1)),
                    order=max_order,
                )
                added += 1

            total_q = quiz.questions.count()
            messages.success(request, f'Quiz "{quiz.title}" saved — {total_q} question(s) total.')
            return redirect('dashboard:quiz_builder')

        except Topic.DoesNotExist:
            messages.error(request, 'Topic not found or access denied.')
        except Exception as e:
            messages.error(request, f'Error saving quiz: {str(e)}')

    # ── GET: build topic → quiz lookup for JS pre-fill ───────────────
    import json
    topic_quiz_data = {}
    for course in courses:
        for topic in course.topics.all():
            quiz = Quiz.objects.filter(topic=topic).first()
            if quiz:
                questions = []
                for q in quiz.questions.order_by('order'):
                    questions.append({
                        'id': q.id,
                        'text': q.text,
                        'type': q.question_type,
                        'opt_a': q.option_a or '',
                        'opt_b': q.option_b or '',
                        'opt_c': q.option_c or '',
                        'opt_d': q.option_d or '',
                        'correct': q.correct_answer or '',
                        'marks': q.marks,
                        'explanation': q.explanation or '',
                    })
                topic_quiz_data[str(topic.id)] = {
                    'id': quiz.id,
                    'title': quiz.title,
                    'pass_threshold': quiz.pass_threshold,
                    'time_limit': quiz.time_limit,
                    'question_type': quiz.question_type,
                    'questions': questions,
                }

    return render(request, 'dashboard/quiz_builder.html', {
        'courses': courses,
        'topic_quiz_data': json.dumps(topic_quiz_data),
    })


@lecturer_required
def quiz_edit(request, quiz_pk):
    quiz = get_object_or_404(Quiz, pk=quiz_pk, created_by=request.user)
    courses = Course.objects.filter(lecturer=request.user)

    if request.method == 'POST':
        action = request.POST.get('action', 'save')

        # ── Delete quiz ───────────────────────────────────────────────
        if action == 'delete':
            topic_title = quiz.topic.title
            quiz.delete()
            messages.success(request, f'Quiz for "{topic_title}" deleted.')
            return redirect('dashboard:lecturer_courses')

        # ── Save edits ────────────────────────────────────────────────
        title         = request.POST.get('title', '').strip()
        pass_mark     = request.POST.get('pass_mark', 60)
        time_limit    = request.POST.get('time_limit', 20)
        question_type = request.POST.get('question_type', 'MCQ')

        quiz.title          = title or quiz.title
        quiz.pass_threshold = float(pass_mark)
        quiz.time_limit     = int(time_limit)
        quiz.question_type  = question_type
        quiz.save()

        # ── Handle existing questions ─────────────────────────────────
        existing_ids = request.POST.getlist('existing_question_ids[]')
        for qid in existing_ids:
            delete_flag = request.POST.get(f'delete_question_{qid}')
            try:
                question = Question.objects.get(pk=qid, quiz=quiz)
                if delete_flag:
                    question.delete()
                else:
                    question.text           = request.POST.get(f'q_text_{qid}', question.text).strip()
                    question.option_a       = request.POST.get(f'q_opt_a_{qid}', '')
                    question.option_b       = request.POST.get(f'q_opt_b_{qid}', '')
                    question.option_c       = request.POST.get(f'q_opt_c_{qid}', '')
                    question.option_d       = request.POST.get(f'q_opt_d_{qid}', '')
                    question.correct_answer = request.POST.get(f'q_correct_{qid}', question.correct_answer)
                    question.save()
            except Question.DoesNotExist:
                pass

        # ── Handle new questions ──────────────────────────────────────
        import re
        new_question_data = {}
        for key, value in request.POST.items():
            if key.startswith('new_questions['):
                match = re.match(r'new_questions\[(\d+)\]\[(\w+)\]', key)
                if match:
                    idx, field = match.groups()
                    if idx not in new_question_data:
                        new_question_data[idx] = {}
                    new_question_data[idx][field] = value

        current_max = quiz.questions.aggregate(m=models.Max('order'))['m'] or 0
        for idx in sorted(new_question_data.keys(), key=int):
            q_data = new_question_data[idx]
            if not q_data.get('text', '').strip():
                continue
            current_max += 1
            Question.objects.create(
                quiz=quiz,
                text=q_data['text'].strip(),
                question_type=question_type,
                option_a=q_data.get('opt_a', ''),
                option_b=q_data.get('opt_b', ''),
                option_c=q_data.get('opt_c', ''),
                option_d=q_data.get('opt_d', ''),
                correct_answer=q_data.get('correct', q_data.get('model_answer', '')),
                marks=int(q_data.get('marks', 1)),
                order=current_max,
            )

        messages.success(request, f'Quiz "{quiz.title}" updated successfully!')
        return redirect('dashboard:lecturer_courses')

    context = {
        'quiz': quiz,
        'courses': courses,
        'questions': quiz.questions.order_by('order'),
        'editing': True,
    }
    return render(request, 'dashboard/quiz_builder.html', context)


@lecturer_required
def quiz_delete(request, quiz_pk):
    if request.method == 'POST':
        quiz = get_object_or_404(Quiz, pk=quiz_pk, created_by=request.user)
        topic_title = quiz.topic.title
        quiz.delete()
        messages.success(request, f'Quiz for "{topic_title}" deleted.')
    return redirect('dashboard:lecturer_courses')


@lecturer_required
def exam_builder(request):
    from exams.models import Exam, ExamQuestion
    courses = Course.objects.filter(lecturer=request.user)

    if request.method == 'POST':
        course_id = request.POST.get('course')
        pass_mark  = request.POST.get('pass_mark', 60)
        time_limit = request.POST.get('time_limit', 60)   # minutes in form
        question_type = request.POST.get('question_type', 'mcq')

        if not course_id:
            messages.error(request, 'Please select a course.')
            return render(request, 'dashboard/exam_builder.html', {'courses': courses})

        try:
            course = Course.objects.get(pk=course_id, lecturer=request.user)
            exam, _ = Exam.objects.get_or_create(
                course=course,
                defaults={
                    'pass_threshold': int(pass_mark),
                    'time_limit': int(time_limit) * 60,   # store as seconds
                }
            )
            exam.pass_threshold = int(pass_mark)
            exam.time_limit = int(time_limit) * 60
            exam.save()

            import re
            question_data = {}
            for key, value in request.POST.items():
                if key.startswith('questions['):
                    match = re.match(r'questions\[(\d+)\]\[(\w+)\]', key)
                    if match:
                        idx, field = match.groups()
                        if idx not in question_data:
                            question_data[idx] = {}
                        question_data[idx][field] = value

            created_count = 0
            for idx in sorted(question_data.keys(), key=int):
                q_data = question_data[idx]
                if not q_data.get('text', '').strip():
                    continue
                q_type = 'mcq' if question_type == 'mcq' else 'short'
                ExamQuestion.objects.create(
                    exam=exam,
                    text=q_data['text'].strip(),
                    type=q_type,
                    option_a=q_data.get('opt_a', ''),
                    option_b=q_data.get('opt_b', ''),
                    option_c=q_data.get('opt_c', ''),
                    option_d=q_data.get('opt_d', ''),
                    correct_answer=q_data.get('correct', q_data.get('model_answer', '')),
                    order=int(idx) + 1,
                )
                created_count += 1

            messages.success(request, f'Exam saved for "{course.title}" with {created_count} question(s)!')
            return redirect('dashboard:lecturer_courses')

        except Course.DoesNotExist:
            messages.error(request, 'Invalid course selected.')
        except Exception as e:
            messages.error(request, f'Error saving exam: {str(e)}')

    return render(request, 'dashboard/exam_builder.html', {'courses': courses})


@lecturer_required
def upload_notes(request):
    if request.method == 'POST':
        topic_id = request.POST.get('topic')
        title = request.POST.get('title')
        description = request.POST.get('description', '')
        file = request.FILES.get('file')

        missing = []
        if not topic_id: missing.append('topic')
        if not title: missing.append('title')
        if not file: missing.append('file')

        if missing:
            messages.error(request, f'Missing required fields: {", ".join(missing)}')
            return redirect('dashboard:upload_notes')

        try:
            topic = Topic.objects.get(id=topic_id, course__lecturer=request.user)
            Note.objects.create(
                topic=topic,
                title=title,
                description=description,
                file=file,
                uploaded_by=request.user,
                is_published=True,
            )
            messages.success(request, f'Notes "{title}" uploaded for {topic.title}!')
        except Topic.DoesNotExist:
            messages.error(request, 'Invalid topic selected.')
        except Exception as e:
            messages.error(request, f'Error uploading notes: {str(e)}')

        return redirect('dashboard:upload_notes')

    courses = Course.objects.filter(lecturer=request.user).prefetch_related('topics')
    topics = Topic.objects.filter(course__lecturer=request.user).select_related('course')
    existing_notes = Note.objects.filter(
        topic__course__lecturer=request.user
    ).select_related('topic__course').order_by('-uploaded_at')

    return render(request, 'dashboard/upload_notes.html', {
        'courses': courses,
        'topics': topics,
        'existing_notes': existing_notes,
    })


@lecturer_required
def lecturer_analytics(request):
    courses = Course.objects.filter(lecturer=request.user)
    student_analytics = CourseRetentionSummary.objects.filter(
        course__lecturer=request.user
    ).select_related('student', 'course').order_by('avg_retention')
    context = {'courses': courses, 'student_analytics': student_analytics}
    return render(request, 'dashboard/retention_charts.html', context)


@lecturer_required
def student_list(request):
    from accounts.models import User

    students = User.objects.filter(
        enrollments__course__lecturer=request.user
    ).distinct()

    student_data = []
    for student in students:
        enrollments = Enrollment.objects.filter(
            student=student,
            course__lecturer=request.user
        ).select_related('course')

        courses_info = []
        for enrollment in enrollments:
            avg = StudentMetric.objects.filter(
                student=student,
                topic__course=enrollment.course
            ).aggregate(avg=Avg('current_retention_probability'))['avg'] or 0
            courses_info.append({
                'course': enrollment.course,
                'avg_retention': round(avg * 100),
                'enrolled_at': enrollment.enrolled_at,
            })

        last_attempt = QuizAttempt.objects.filter(
            student=student,
            quiz__topic__course__lecturer=request.user
        ).order_by('-started_at').first()

        student_data.append({
            'student': student,
            'courses_info': courses_info,
            'enrolled_courses': len(courses_info),
            'last_active': last_attempt.started_at if last_attempt else None,
        })

    context = {
        'student_data': student_data,
        'total_students': len(student_data),
    }
    return render(request, 'dashboard/student_list.html', context)


@lecturer_required
def student_detail(request, pk):
    from accounts.models import User

    student = get_object_or_404(User, pk=pk)

    enrollments = Enrollment.objects.filter(
        student=student,
        course__lecturer=request.user
    ).select_related('course').order_by('enrolled_at')

    metrics = StudentMetric.objects.filter(
        student=student,
        topic__course__lecturer=request.user
    ).select_related('topic', 'topic__course').order_by('topic__course__id', 'topic__order_index')

    attempts = QuizAttempt.objects.filter(
        student=student,
        quiz__topic__course__lecturer=request.user
    ).select_related('quiz__topic', 'quiz__topic__course').order_by('-started_at')

    course_data = []
    for enrollment in enrollments:
        course = enrollment.course
        course_metrics = [m for m in metrics if m.topic.course_id == course.id]
        avg = (
            sum(m.retention_percent for m in course_metrics) / len(course_metrics)
            if course_metrics else 0
        )
        topics_done = TopicProgress.objects.filter(
            student=student, topic__course=course, is_completed=True
        ).count()
        course_data.append({
            'course': course,
            'enrolled_at': enrollment.enrolled_at,
            'avg_retention': round(avg),
            'topics_done': topics_done,
            'total_topics': course.topics.count(),
            'metrics': course_metrics,
        })

    last_attempt = attempts.first()

    context = {
        'student': student,
        'course_data': course_data,
        'attempts': attempts[:10],
        'last_active': last_attempt.started_at if last_attempt else None,
        'total_attempts': attempts.count(),
    }
    return render(request, 'dashboard/student_detail.html', context)


@lecturer_required
def retention_charts(request):
    courses = Course.objects.filter(lecturer=request.user)
    student_analytics = CourseRetentionSummary.objects.filter(
        course__lecturer=request.user
    ).select_related('student', 'course').order_by('avg_retention')

    # Risk distribution counts across all lecturer courses
    all_metrics = StudentMetric.objects.filter(topic__course__lecturer=request.user)
    on_track = all_metrics.filter(current_retention_probability__gte=0.75).values('student').distinct().count()
    at_risk   = all_metrics.filter(
        current_retention_probability__gte=0.50,
        current_retention_probability__lt=0.75
    ).values('student').distinct().count()
    critical  = all_metrics.filter(current_retention_probability__lt=0.50).values('student').distinct().count()
    total_students = on_track + at_risk + critical

    # Per-summary topic metrics for heatmap
    for summary in student_analytics:
        summary.topic_metrics = StudentMetric.objects.filter(
            student=summary.student,
            topic__course=summary.course
        ).select_related('topic').order_by('topic__order_index')

    context = {
        'courses': courses,
        'student_analytics': student_analytics,
        'on_track': on_track,
        'at_risk': at_risk,
        'critical': critical,
        'total_students': total_students,
    }
    return render(request, 'dashboard/retention_charts.html', context)



def _update_retention_and_notify(student, topic, quiz, attempt):
    """
    After every quiz attempt:
    1. Capture REAL behavioural data — actual time spent, error rate,
       attempts count, response speed.
    2. Update StudentMetric and recalculate Ebbinghaus retention.
    3. Predict when retention will drop to 60% and schedule a reminder.
    4. Fire alert immediately if already below 60%.
    """
    from analytics.models import StudentMetric, CourseRetentionSummary
    from notifications.models import send_retention_alert, Notification
    from quizzes.models import StudentAnswer
    from django.utils import timezone
    import math

    answers = StudentAnswer.objects.filter(attempt=attempt)
    total_q = answers.count()
    if total_q == 0:
        return

    # ── 1. Real behavioural data ──────────────────────────────────────

    # Actual time spent = now - attempt.started_at (in minutes)
    time_spent = (timezone.now() - attempt.started_at).total_seconds() / 60.0
    # Clamp: minimum 1 min, maximum = quiz time limit
    time_limit_mins = quiz.time_limit or 20
    time_spent = max(1.0, min(time_spent, time_limit_mins))

    wrong = answers.filter(is_correct=False).count()
    error_rate = wrong / total_q  # 0.0 perfect – 1.0 all wrong

    # Avg seconds per question (actual, not limit-based)
    response_speed = (time_spent * 60.0) / total_q

    # Total attempts across all sessions for this quiz
    attempts_count = QuizAttempt.objects.filter(
        student=student, quiz=quiz
    ).count()

    # ── 2. Update StudentMetric ───────────────────────────────────────
    metric, created = StudentMetric.objects.get_or_create(
        student=student,
        topic=topic,
        defaults={
            'study_time_minutes': time_spent,
            'attempts_count':     attempts_count,
            'error_rate':         error_rate,
            'response_speed':     response_speed,
        }
    )
    if not created:
        # Accumulate study time across sessions
        metric.study_time_minutes += time_spent
        metric.attempts_count     = attempts_count
        metric.error_rate         = error_rate      # latest attempt's error rate
        metric.response_speed     = response_speed
        metric.save(update_fields=[
            'study_time_minutes', 'attempts_count',
            'error_rate', 'response_speed',
        ])

    # ── 3. Recalculate Ebbinghaus retention ──────────────────────────
    metric.refresh_retention()

    # ── 4. Update CourseRetentionSummary ─────────────────────────────
    all_metrics = StudentMetric.objects.filter(
        student=student, topic__course=topic.course
    )
    if all_metrics.exists():
        avg = all_metrics.aggregate(
            avg=Avg('current_retention_probability')
        )['avg'] or 0.0
        at_risk_count = all_metrics.filter(
            current_retention_probability__lt=settings.RETENTION_THRESHOLD
        ).count()
        CourseRetentionSummary.objects.update_or_create(
            student=student,
            course=topic.course,
            defaults={
                'avg_retention':   avg,
                'topics_at_risk':  at_risk_count,
            }
        )

    # ── 5. Predict drop date & fire smart notifications ──────────────
    threshold = getattr(settings, 'RETENTION_THRESHOLD', 0.60)
    recent_cutoff = timezone.now() - timezone.timedelta(hours=24)
    already_sent = Notification.objects.filter(
        user=student,
        notification_type='RETENTION',
        topic=topic,
        created_at__gte=recent_cutoff,
    ).exists()

    if not already_sent:
        r = metric.current_retention_probability
        days_left = metric.days_until_threshold(threshold)

        if r < threshold:
            # Already below 60% — urgent alert
            Notification.objects.create(
                user=student,
                notification_type='RETENTION',
                channel='IN_APP',
                topic=topic,
                course=topic.course,
                title=f'Retention low — {topic.title}',
                message=(
                    f'Your retention for "{topic.title}" has dropped to '
                    f'{round(r * 100)}% (below the 60% threshold). '
                    f'You spent {round(metric.study_time_minutes, 1)} mins studying '
                    f'across {metric.attempts_count} attempt(s). '
                    f'Revisit the notes and retake the quiz to rebuild your memory.'
                ),
            )
        elif days_left is not None and days_left <= 3:
            # Will drop within 3 days — advance warning
            drop_date = timezone.now() + timezone.timedelta(days=days_left)
            Notification.objects.create(
                user=student,
                notification_type='RETENTION',
                channel='IN_APP',
                topic=topic,
                course=topic.course,
                title=f'Revision due soon — {topic.title}',
                message=(
                    f'Your retention for "{topic.title}" is {round(r * 100)}% '
                    f'and will drop below 60% in {round(days_left, 1)} day(s) '
                    f'(around {drop_date.strftime("%A, %d %b")}). '
                    f'You took {round(metric.response_speed)}s per question on average. '
                    f'A quick revision session now will keep you on track.'
                ),
            )
        else:
            # Retention is healthy — just log it silently, no notification needed
            pass

# ─────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────

def _build_topic_data(user, course):
    """Return annotated topic list for a course and student."""
    topic_data = []
    for topic in course.topics.order_by('order_index'):
        progress = TopicProgress.objects.filter(student=user, topic=topic).first()
        quiz = Quiz.objects.filter(topic=topic, is_active=True).first()
        best = None
        if quiz:
            best = QuizAttempt.objects.filter(
                student=user, quiz=quiz
            ).order_by('-percentage', '-started_at').first()
        is_unlocked = progress.is_unlocked if progress else False
        is_completed = progress.is_completed if progress else False
        topic_data.append({
            'topic': topic,
            'is_done': is_completed,
            'is_active': is_unlocked and not is_completed,
            'is_locked': not is_unlocked,
            'quiz_score': round(best.score) if best and best.score else None,
        })
    return topic_data


# ─────────────────────────────────────────
# Student views
# ─────────────────────────────────────────

@student_required
def student_home(request):
    user = request.user
    from datetime import datetime

    enrolled_courses = Enrollment.objects.filter(student=user).select_related('course')

    enrolled_courses_list = []
    for enrollment in enrolled_courses:
        course = enrollment.course
        topics = Topic.objects.filter(course=course).order_by('order_index')
        completed_topics = TopicProgress.objects.filter(
            student=user, topic__course=course, is_completed=True
        ).count()
        total_topics = topics.count()
        exam_ready = completed_topics == total_topics and total_topics > 0

        topics_data = []
        for topic in topics:
            progress = TopicProgress.objects.filter(student=user, topic=topic).first()
            if progress:
                if progress.is_completed:
                    status = 'completed'
                elif progress.is_unlocked:
                    status = 'current'
                else:
                    status = 'locked'
            else:
                if topic.order_index == 1:
                    status = 'current'
                    TopicProgress.objects.get_or_create(
                        student=user,
                        topic=topic,
                        defaults={'is_unlocked': True, 'is_completed': False},
                    )
                else:
                    status = 'locked'

            topics_data.append({
                'id': topic.id,
                'name': topic.title,
                'order': topic.order_index,
                'status': status,
            })

        enrolled_courses_list.append({
            'id': course.id,
            'code': course.code,
            'name': course.title,
            'topics': topics_data,
            'completed_topics': completed_topics,
            'total_topics': total_topics,
            'progress_percentage': round(completed_topics / total_topics * 100) if total_topics else 0,
            'exam_ready': exam_ready,
        })

    metrics = StudentMetric.objects.filter(student=user).select_related('topic')
    avg_data = metrics.aggregate(avg=Avg('current_retention_probability'))
    avg_retention = round((avg_data['avg'] or 0) * 100)

    # Retention breakdown counts
    topics_above_75 = metrics.filter(current_retention_probability__gte=0.75).count()
    topics_at_risk  = metrics.filter(
        current_retention_probability__gte=0.50,
        current_retention_probability__lt=0.75
    ).count()
    topics_critical = metrics.filter(current_retention_probability__lt=0.50).count()

    # At-risk topics for alert banner
    at_risk_topics = [
        {'name': m.topic.title, 'retention': m.retention_percent}
        for m in metrics.filter(
            current_retention_probability__lt=settings.RETENTION_THRESHOLD
        ).order_by('current_retention_probability')[:5]
    ]

    # Per-topic retention with decay and review date
    from django.utils import timezone as tz
    import math
    retention_topics = []
    for m in metrics.order_by('current_retention_probability'):
        days_left = m.days_until_threshold()
        if days_left is not None and days_left > 0:
            review_date = (tz.now() + tz.timedelta(days=days_left)).strftime('%d %b %Y')
            review_days = round(days_left, 1)
        elif m.current_retention_probability < 0.60:
            review_date = 'Overdue'
            review_days = 0
        else:
            review_date = 'Stable'
            review_days = None

        # Forgetting rate: % lost per day = 1/S * 100
        s = m.decay_constant or 1
        forgetting_rate = round((1 / s) * 100, 1)

        retention_topics.append({
            'name': m.topic.title,
            'retention': m.retention_percent,
            'r0': round(m.initial_retention_probability * 100),
            'decay_days': round(s, 1),
            'forgetting_rate': forgetting_rate,
            'review_date': review_date,
            'review_days': review_days,
            'status': m.retention_status,
            'attempts': m.attempts_count,
            'study_mins': round(m.study_time_minutes, 1),
        })
    ring_dash_value = round(avg_retention / 100 * 201)

    topics_completed = TopicProgress.objects.filter(student=user, is_completed=True).count()
    total_topics_all = Topic.objects.filter(course__enrollments__student=user).count()
    quizzes_passed = QuizAttempt.objects.filter(student=user, passed=True).count()
    total_quizzes = QuizAttempt.objects.filter(student=user).count()
    pass_rate = round(quizzes_passed / total_quizzes * 100) if total_quizzes > 0 else 0

    recent_notifications = Notification.objects.filter(user=user).order_by('-created_at')[:5]
    unread_count = Notification.objects.filter(user=user, is_read=False).count()

    hour = datetime.now().hour
    greeting = 'morning' if hour < 12 else 'afternoon' if hour < 18 else 'evening'

    context = {
        'user': user,
        'greeting': greeting,
        'enrolled_courses_count': enrolled_courses.count(),
        'enrolled_courses_list': enrolled_courses_list,
        'topics_completed': topics_completed,
        'topics_remaining': total_topics_all - topics_completed,
        'avg_retention': avg_retention,
        'quizzes_passed': quizzes_passed,
        'pass_rate': pass_rate,
        'recent_notifications': recent_notifications,
        'unread_notifications_count': unread_count,
        'metrics': metrics.order_by('current_retention_probability')[:6],
        'topics_above_75': topics_above_75,
        'topics_at_risk': topics_at_risk,
        'topics_critical': topics_critical,
        'at_risk_topics': at_risk_topics,
        'retention_topics': retention_topics,  # full list with decay + review
        'ring_dash_value': ring_dash_value,
    }
    return render(request, 'dashboard/student_dashboard.html', context)


@student_required
def my_courses(request):
    user = request.user
    enrollments = Enrollment.objects.filter(
        student=user
    ).select_related('course').prefetch_related('course__topics')

    enrolled_courses_list = []
    for enrollment in enrollments:
        course = enrollment.course
        total = course.topics.count()
        completed = TopicProgress.objects.filter(
            student=user, topic__course=course, is_completed=True
        ).count()
        enrolled_courses_list.append({
            'course': course,
            'enrollment': enrollment,
            'total_topics': total,
            'completed_topics': completed,
            'progress_percent': round((completed / total) * 100) if total else 0,
            'topic_data': _build_topic_data(user, course),
            'exam_ready': total > 0 and completed == total,
        })

    context = {
        'enrolled_courses_list': enrolled_courses_list,
        'page_title': 'My Courses',
    }
    return render(request, 'dashboard/my_courses.html', context)


@student_required
def browse_courses(request):
    all_courses = Course.objects.filter(
        is_active=True
    ).select_related('lecturer').prefetch_related('topics', 'enrollments')

    enrolled_ids = set(
        Enrollment.objects.filter(
            student=request.user
        ).values_list('course_id', flat=True)
    )
    for course in all_courses:
        course.user_is_enrolled = course.pk in enrolled_ids

    context = {'all_courses': all_courses}
    return render(request, 'dashboard/browse_courses.html', context)


@student_required
def enrol_course(request, course_pk):
    if request.method == 'POST':
        course = get_object_or_404(Course, pk=course_pk, is_active=True)
        enrollment, created = Enrollment.objects.get_or_create(
            student=request.user,
            course=course,
        )
        if created:
            first_topic = course.topics.order_by('order_index').first()
            if first_topic:
                TopicProgress.objects.get_or_create(
                    student=request.user,
                    topic=first_topic,
                    defaults={'is_unlocked': True},
                )
            messages.success(request, f'Successfully enrolled in {course.code}: {course.title}!')
        else:
            messages.info(request, f'You are already enrolled in {course.code}.')
        return redirect('dashboard:my_courses')
    return redirect('dashboard:browse_courses')


@student_required
def course_study(request, pk):
    course = get_object_or_404(Course, pk=pk)
    get_object_or_404(Enrollment, student=request.user, course=course)

    topic_data = _build_topic_data(request.user, course)
    current_topic = next(
        (t['topic'] for t in topic_data if t['is_active']),
        topic_data[0]['topic'] if topic_data else None,
    )

    notes = []
    if current_topic:
        notes = Note.objects.filter(topic=current_topic, is_published=True).order_by('-uploaded_at')

    quiz_passed = False
    quiz_attempted = False
    pass_threshold = 60

    if current_topic:
        quiz = Quiz.objects.filter(topic=current_topic).first()
        if quiz:
            pass_threshold = quiz.pass_threshold
            last = QuizAttempt.objects.filter(
                student=request.user, quiz=quiz
            ).order_by('-started_at').first()
            if last:
                quiz_attempted = True
                quiz_passed = last.passed

    completed = sum(1 for t in topic_data if t['is_done'])
    total = len(topic_data)

    context = {
        'course': course,
        'topics': topic_data,
        'topic': current_topic,
        'notes': notes,
        'quiz_passed': quiz_passed,
        'quiz_attempted': quiz_attempted,
        'pass_threshold': pass_threshold,
        'progress_percent': round((completed / total) * 100) if total else 0,
    }
    return render(request, 'dashboard/course_study.html', context)


@student_required
def topic_study(request, course_pk, pk):
    course = get_object_or_404(Course, pk=course_pk)
    topic = get_object_or_404(Topic, pk=pk, course=course)
    get_object_or_404(Enrollment, student=request.user, course=course)

    progress = TopicProgress.objects.filter(student=request.user, topic=topic).first()
    # Allow revisiting: block only truly locked topics (never unlocked)
    # Completed topics can always be revisited for notes and quiz retries
    if not (progress and progress.is_unlocked) and not (progress and progress.is_completed):
        messages.warning(request, 'Complete the previous topic first.')
        return redirect('dashboard:course_study', pk=course_pk)

    notes = Note.objects.filter(topic=topic, is_published=True).order_by('-uploaded_at')
    quiz_passed = False
    quiz_attempted = False
    pass_threshold = 60

    quiz = Quiz.objects.filter(topic=topic, is_active=True).first()
    if quiz:
        pass_threshold = quiz.pass_threshold
        attempts = QuizAttempt.objects.filter(
            student=request.user, quiz=quiz
        ).order_by('-started_at')
        last = attempts.first()
        if last:
            quiz_attempted = True
            quiz_passed = last.passed
        # Always allow retaking — pass count for display
        quiz_attempt_count = attempts.count()

    topic_data = _build_topic_data(request.user, course)
    completed = sum(1 for t in topic_data if t['is_done'])
    total = len(topic_data)

    context = {
        'course': course,
        'topic': topic,
        'topics': topic_data,
        'notes': notes,
        'quiz_passed': quiz_passed,
        'quiz_attempted': quiz_attempted,
        'pass_threshold': pass_threshold,
        'progress_percent': round((completed / total) * 100) if total else 0,
    }
    return render(request, 'dashboard/course_study.html', context)


@student_required
def take_quiz(request, topic_pk):
    topic = get_object_or_404(Topic, pk=topic_pk, course__enrollments__student=request.user)

    quiz = Quiz.objects.filter(topic=topic, is_active=True).first()
    if not quiz:
        messages.error(request, f'No quiz available for "{topic.title}". Contact your lecturer.')
        return redirect('dashboard:course_study', pk=topic.course.id)

    questions = quiz.questions.all().order_by('order')
    if not questions.exists():
        messages.warning(request, f'This quiz has no questions yet. Contact your lecturer.')
        return redirect('dashboard:course_study', pk=topic.course.id)

    context = {
        'topic': topic,
        'course': topic.course,
        'quiz': quiz,
        'questions': questions,
        'time_limit_seconds': quiz.time_limit * 60,
    }
    return render(request, 'dashboard/take_quiz.html', context)


@student_required
def submit_quiz(request, topic_pk):
    if request.method != 'POST':
        return redirect('dashboard:take_quiz', topic_pk=topic_pk)

    from quizzes.models import StudentAnswer

    topic = get_object_or_404(Topic, pk=topic_pk)
    quiz = Quiz.objects.filter(topic=topic, is_active=True).first()
    if not quiz:
        messages.error(request, 'Quiz not found.')
        return redirect('dashboard:course_study', pk=topic.course.id)

    # Create attempt
    attempt = QuizAttempt.objects.create(
        student=request.user,
        quiz=quiz,
    )

    # Save each answer and score it
    for question in quiz.questions.all():
        submitted = request.POST.get(f'question_{question.id}', '').strip()
        result = question.check_answer(submitted)
        StudentAnswer.objects.create(
            attempt=attempt,
            question=question,
            answer_text=submitted,
            is_correct=result['is_correct'],
            marks_earned=result['score'],
            feedback=result['feedback'],
        )

    # Calculate final score
    percentage = attempt.calculate_score()
    passed = attempt.passed

    # ── Update StudentMetric and check retention ──────────────────────
    _update_retention_and_notify(request.user, topic, quiz, attempt)
    # ─────────────────────────────────────────────────────────────────

    if passed:
        messages.success(
            request,
            f'You passed with {percentage:.1f}%! Well done!'
        )
        progress, _ = TopicProgress.objects.get_or_create(
            student=request.user,
            topic=topic,
            defaults={'is_unlocked': True, 'is_completed': True},
        )
        progress.is_completed = True
        progress.completed_at = timezone.now()
        progress.save()

        # ── Set retention to 100% on topic completion ─────────────────
        from analytics.models import StudentMetric
        metric, _ = StudentMetric.objects.get_or_create(
            student=request.user,
            topic=topic,
        )
        metric.current_retention_probability = 1.0
        metric.initial_retention_probability = 1.0
        metric.last_studied = timezone.now()
        metric.save(update_fields=[
            'current_retention_probability',
            'initial_retention_probability',
            'last_studied',
        ])

        # Update course retention summary
        from analytics.models import CourseRetentionSummary
        from django.db.models import Avg
        avg = StudentMetric.objects.filter(
            student=request.user,
            topic__course=topic.course,
        ).aggregate(a=Avg('current_retention_probability'))['a'] or 0
        CourseRetentionSummary.objects.update_or_create(
            student=request.user,
            course=topic.course,
            defaults={
                'avg_retention': avg,
                'last_updated': timezone.now(),
            }
        )
        # ─────────────────────────────────────────────────────────────

        next_topic = Topic.objects.filter(
            course=topic.course, order_index=topic.order_index + 1
        ).first()
        if next_topic:
            TopicProgress.objects.get_or_create(
                student=request.user,
                topic=next_topic,
                defaults={'is_unlocked': True, 'is_completed': False},
            )
            messages.info(request, f'"{next_topic.title}" is now unlocked!')

            # ── Quiz reminder for the newly unlocked topic ────────────
            from notifications.models import send_quiz_reminder, Notification
            already = Notification.objects.filter(
                user=request.user,
                notification_type='QUIZ',
                topic=next_topic,
            ).exists()
            if not already:
                send_quiz_reminder(request.user, next_topic)
            # ─────────────────────────────────────────────────────────

        # ── Exam reminder if all topics done ─────────────────────────
        total_topics = topic.course.topics.count()
        completed_topics = TopicProgress.objects.filter(
            student=request.user,
            topic__course=topic.course,
            is_completed=True
        ).count()
        if completed_topics >= total_topics:
            from notifications.models import send_exam_reminder
            send_exam_reminder(request.user, topic.course)
        # ─────────────────────────────────────────────────────────────

    else:
        messages.warning(
            request,
            f'You scored {percentage:.1f}% (need {quiz.pass_threshold}% to pass). '
            f'Review the material and try again!'
        )

    return redirect('dashboard:course_study', pk=topic.course.id)


@student_required
def quiz_result(request, attempt_id):
    from quizzes.models import StudentAnswer

    attempt = get_object_or_404(QuizAttempt, id=attempt_id, student=request.user)
    answers = StudentAnswer.objects.filter(attempt=attempt).select_related('question')

    context = {
        'attempt': attempt,
        'quiz': attempt.quiz,
        'answers': answers,
        'correct_count': answers.filter(is_correct=True).count(),
        'incorrect_count': answers.filter(is_correct=False).count(),
        'total_questions': answers.count(),
    }
    return render(request, 'dashboard/quiz_result.html', context)


@student_required
def take_exam(request, course_pk):
    from exams.models import Exam, ExamAttempt

    course = get_object_or_404(Course, pk=course_pk)
    get_object_or_404(Enrollment, student=request.user, course=course)

    total = course.topics.count()
    completed = TopicProgress.objects.filter(
        student=request.user, topic__course=course, is_completed=True
    ).count()

    if total > 0 and completed < total:
        messages.warning(request, f'Complete all {total} topics before attempting the exam.')
        return redirect('dashboard:course_study', pk=course_pk)

    exam = get_object_or_404(Exam, course=course)
    questions = exam.questions.order_by('order')

    if not questions.exists():
        messages.warning(request, 'This exam has no questions yet. Contact your lecturer.')
        return redirect('dashboard:course_study', pk=course_pk)

    if request.method == 'POST':
        total_q = questions.count()
        correct_count = 0
        for question in questions:
            submitted = request.POST.get(f'question_{question.id}', '').strip().upper()
            correct = question.correct_answer.strip().upper()
            if submitted == correct:
                correct_count += 1

        score = round((correct_count / total_q) * 100) if total_q else 0
        passed = score >= exam.pass_threshold

        ExamAttempt.objects.create(
            student=request.user,
            exam=exam,
            score=score,
            passed=passed,
        )

        if passed:
            messages.success(request, f'Congratulations! You passed with {score}%!')
            # ── Achievement notification ──────────────────────────────
            from notifications.models import Notification
            Notification.objects.create(
                user=request.user,
                notification_type='ACHIEVEMENT',
                channel='IN_APP',
                course=course,
                title=f'Course Complete — {course.code}!',
                message=(
                    f'You passed the {course.title} exam with {score}%. '
                    f'You have successfully completed this course!'
                ),
            )
            # ─────────────────────────────────────────────────────────
        else:
            messages.warning(request, f'You scored {score}% (need {exam.pass_threshold}% to pass). Try again!')

        return redirect('dashboard:my_exams')

    # Last attempt for context
    last_attempt = ExamAttempt.objects.filter(
        student=request.user, exam=exam
    ).order_by('-attempted_at').first()

    context = {
        'course': course,
        'exam': exam,
        'questions': questions,
        'time_limit_seconds': exam.time_limit,   # already in seconds
        'last_attempt': last_attempt,
    }
    return render(request, 'dashboard/take_exam.html', context)


@student_required
def my_progress(request):
    user = request.user
    metrics = StudentMetric.objects.filter(
        student=user
    ).select_related('topic__course').order_by('-current_retention_probability')

    avg_data = metrics.aggregate(avg=Avg('current_retention_probability'))
    avg_retention = round((avg_data['avg'] or 0) * 100)

    quiz_history = QuizAttempt.objects.filter(
        student=user
    ).select_related('quiz__topic__course').order_by('-started_at')

    context = {
        'metrics': metrics,
        'quiz_history': quiz_history,
        'avg_retention': avg_retention,
    }
    return render(request, 'dashboard/student_progress.html', context)


@student_required
def my_quizzes(request):
    quiz_history = QuizAttempt.objects.filter(
        student=request.user
    ).select_related('quiz__topic__course').order_by('-started_at')

    context = {
        'quiz_history': quiz_history,
        'filter_type': 'quiz',
    }
    return render(request, 'dashboard/student_progress.html', context)


@student_required
def my_exams(request):
    from exams.models import Exam, ExamAttempt

    # All courses student is enrolled in
    enrollments = Enrollment.objects.filter(
        student=request.user
    ).select_related('course').order_by('course__title')

    exam_data = []
    for enrollment in enrollments:
        course = enrollment.course
        exam = Exam.objects.filter(course=course).first()
        if not exam:
            continue

        total_topics = course.topics.count()
        completed_topics = TopicProgress.objects.filter(
            student=request.user, topic__course=course, is_completed=True
        ).count()
        all_done = (total_topics == 0) or (completed_topics >= total_topics)

        attempts = ExamAttempt.objects.filter(
            student=request.user, exam=exam
        ).order_by('-attempted_at')

        best = attempts.order_by('-score').first()
        last = attempts.first()

        exam_data.append({
            'course': course,
            'exam': exam,
            'all_topics_done': all_done,
            'total_topics': total_topics,
            'completed_topics': completed_topics,
            'attempts': attempts,
            'attempt_count': attempts.count(),
            'best': best,
            'last': last,
            'passed': best.passed if best else False,
        })

    context = {'exam_data': exam_data}
    return render(request, 'dashboard/my_exams.html', context)


@login_required
def notifications(request):
    notifs = Notification.objects.filter(user=request.user).order_by('-created_at')
    notifs.filter(is_read=False).update(is_read=True)

    context = {'notifications': notifs, 'unread_count': 0}

    if request.user.role == 'LECTURER':
        return render(request, 'dashboard/lecturer_notifications.html', context)
    return render(request, 'dashboard/student_notifications.html', context)


# ─────────────────────────────────────────
# API helpers
# ─────────────────────────────────────────

@lecturer_required
@require_GET
def get_topics_for_course(request):
    course_id = request.GET.get('course_id')
    if not course_id:
        return JsonResponse({'error': 'No course ID provided'}, status=400)
    try:
        course = Course.objects.get(id=course_id, lecturer=request.user)
        topics = Topic.objects.filter(
            course=course
        ).order_by('order_index').values('id', 'title', 'order_index')
        return JsonResponse(list(topics), safe=False)
    except Course.DoesNotExist:
        return JsonResponse({'error': 'Course not found'}, status=404)


# ─────────────────────────────────────────
# Profile / Account Settings
# ─────────────────────────────────────────

@login_required
def account_settings(request):
    user = request.user

    if request.method == 'POST':
        action = request.POST.get('action', 'profile')

        # ── Update profile details ────────────────────────────────────
        if action == 'profile':
            first_name   = request.POST.get('first_name', '').strip()
            last_name    = request.POST.get('last_name', '').strip()
            phone_number = request.POST.get('phone_number', '').strip()
            sms_notif    = request.POST.get('sms_notifications') == 'on'
            email_notif  = request.POST.get('email_notifications') == 'on'

            if not first_name or not last_name:
                messages.error(request, 'First name and last name are required.')
            else:
                user.first_name          = first_name
                user.last_name           = last_name
                user.phone_number        = phone_number
                user.sms_notifications   = sms_notif
                user.email_notifications = email_notif

                # Profile picture upload
                if 'profile_picture' in request.FILES:
                    # Delete old picture to avoid orphaned files
                    if user.profile_picture:
                        try:
                            import os
                            if os.path.isfile(user.profile_picture.path):
                                os.remove(user.profile_picture.path)
                        except Exception:
                            pass
                    user.profile_picture = request.FILES['profile_picture']

                user.save()
                messages.success(request, 'Profile updated successfully!')

        # ── Change password ───────────────────────────────────────────
        elif action == 'password':
            current_pw  = request.POST.get('current_password', '')
            new_pw      = request.POST.get('new_password', '')
            confirm_pw  = request.POST.get('confirm_password', '')

            if not user.check_password(current_pw):
                messages.error(request, 'Current password is incorrect.')
            elif len(new_pw) < 8:
                messages.error(request, 'New password must be at least 8 characters.')
            elif new_pw != confirm_pw:
                messages.error(request, 'New passwords do not match.')
            else:
                user.set_password(new_pw)
                user.save()
                from django.contrib.auth import update_session_auth_hash
                update_session_auth_hash(request, user)
                messages.success(request, 'Password changed successfully!')

        return redirect('dashboard:account_settings')

    return render(request, 'dashboard/account_settings.html', {'user': user})