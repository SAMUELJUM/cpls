from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Q, Count, Avg

from accounts.models import User
from courses.models import Course, Enrollment, Topic
from quizzes.models import QuizAttempt
from exams.models import Exam, ExamAttempt
from analytics.models import StudentMetric

from .decorators import admin_required


# ─────────────────────────────────────────
# Home / Overview
# ─────────────────────────────────────────

@admin_required
def home(request):
    total_users      = User.objects.count()
    total_students   = User.objects.filter(role='STUDENT').count()
    total_lecturers  = User.objects.filter(role='LECTURER').count()
    total_courses    = Course.objects.count()
    active_courses   = Course.objects.filter(is_active=True).count()
    total_topics     = Topic.objects.count()
    total_enrollments    = Enrollment.objects.count()
    total_quiz_attempts  = QuizAttempt.objects.count()
    total_exam_attempts  = ExamAttempt.objects.count()

    # Avg platform retention
    avg_data = StudentMetric.objects.aggregate(avg=Avg('current_retention_probability'))
    avg_retention = round((avg_data['avg'] or 0) * 100)

    recent_users   = User.objects.order_by('-date_joined')[:8]
    recent_courses = Course.objects.select_related('lecturer').order_by('-id')[:6]

    # Quiz pass rate
    total_q   = QuizAttempt.objects.count()
    passed_q  = QuizAttempt.objects.filter(passed=True).count()
    quiz_pass_rate = round((passed_q / total_q * 100)) if total_q else 0

    # Exam pass rate
    total_e  = ExamAttempt.objects.count()
    passed_e = ExamAttempt.objects.filter(passed=True).count()
    exam_pass_rate = round((passed_e / total_e * 100)) if total_e else 0

    context = {
        'total_users': total_users,
        'total_students': total_students,
        'total_lecturers': total_lecturers,
        'total_courses': total_courses,
        'active_courses': active_courses,
        'total_topics': total_topics,
        'total_enrollments': total_enrollments,
        'total_quiz_attempts': total_quiz_attempts,
        'total_exam_attempts': total_exam_attempts,
        'avg_retention': avg_retention,
        'quiz_pass_rate': quiz_pass_rate,
        'exam_pass_rate': exam_pass_rate,
        'recent_users': recent_users,
        'recent_courses': recent_courses,
    }
    return render(request, 'admin_panel/home.html', context)


# ─────────────────────────────────────────
# Users
# ─────────────────────────────────────────

@admin_required
def users(request):
    role_filter = request.GET.get('role', '')
    search      = request.GET.get('q', '')
    status      = request.GET.get('status', '')

    qs = User.objects.order_by('-date_joined')
    if role_filter:
        qs = qs.filter(role=role_filter)
    if status == 'active':
        qs = qs.filter(is_active=True)
    elif status == 'inactive':
        qs = qs.filter(is_active=False)
    if search:
        qs = qs.filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search)  |
            Q(email__icontains=search)
        )

    context = {
        'users': qs,
        'total': qs.count(),
        'role_filter': role_filter,
        'status': status,
        'search': search,
    }
    return render(request, 'admin_panel/users.html', context)


@admin_required
def user_toggle(request, pk):
    if request.method == 'POST':
        user = get_object_or_404(User, pk=pk)
        if user.is_superuser:
            messages.error(request, 'Cannot deactivate a superuser.')
        else:
            user.is_active = not user.is_active
            user.save()
            verb = 'activated' if user.is_active else 'deactivated'
            messages.success(request, f'{user.get_full_name() or user.email} {verb}.')
    return redirect('admin_panel:users')


@admin_required
def user_role(request, pk):
    if request.method == 'POST':
        user = get_object_or_404(User, pk=pk)
        if user.is_superuser:
            messages.error(request, 'Cannot change role of a superuser.')
        else:
            new_role = request.POST.get('role')
            if new_role in ('STUDENT', 'LECTURER'):
                user.role = new_role
                user.save()
                messages.success(request, f'Role changed to {new_role} for {user.get_full_name() or user.email}.')
            else:
                messages.error(request, 'Invalid role.')
    return redirect('admin_panel:users')


@admin_required
def user_detail(request, pk):
    u = get_object_or_404(User, pk=pk)

    quiz_attempts = QuizAttempt.objects.filter(
        student=u
    ).select_related('quiz__topic__course').order_by('-started_at')[:10]

    exam_attempts = ExamAttempt.objects.filter(
        student=u
    ).select_related('exam__course').order_by('-attempted_at')[:10]

    enrollments = Enrollment.objects.filter(
        student=u
    ).select_related('course').order_by('course__title')

    metrics = StudentMetric.objects.filter(
        student=u
    ).select_related('topic__course').order_by('-current_retention_probability')

    context = {
        'u': u,
        'quiz_attempts': quiz_attempts,
        'exam_attempts': exam_attempts,
        'enrollments': enrollments,
        'metrics': metrics,
        'avg_retention': round((metrics.aggregate(a=Avg('current_retention_probability'))['a'] or 0) * 100),
    }
    return render(request, 'admin_panel/user_detail.html', context)


# ─────────────────────────────────────────
# Courses
# ─────────────────────────────────────────

@admin_required
def courses(request):
    search = request.GET.get('q', '')
    status = request.GET.get('status', '')

    qs = Course.objects.select_related('lecturer').prefetch_related('topics', 'enrollments').order_by('-id')
    if search:
        qs = qs.filter(
            Q(title__icontains=search) |
            Q(code__icontains=search)  |
            Q(lecturer__first_name__icontains=search) |
            Q(lecturer__last_name__icontains=search)
        )
    if status == 'active':
        qs = qs.filter(is_active=True)
    elif status == 'inactive':
        qs = qs.filter(is_active=False)

    context = {'courses': qs, 'total': qs.count(), 'search': search, 'status': status}
    return render(request, 'admin_panel/courses.html', context)


@admin_required
def course_toggle(request, pk):
    if request.method == 'POST':
        course = get_object_or_404(Course, pk=pk)
        course.is_active = not course.is_active
        course.save()
        verb = 'activated' if course.is_active else 'deactivated'
        messages.success(request, f'"{course.title}" {verb}.')
    return redirect('admin_panel:courses')


# ─────────────────────────────────────────
# Lecturers
# ─────────────────────────────────────────

@admin_required
def lecturers(request):
    search = request.GET.get('q', '')
    qs = User.objects.filter(role='LECTURER').order_by('first_name', 'last_name')
    if search:
        qs = qs.filter(Q(first_name__icontains=search) | Q(last_name__icontains=search) | Q(email__icontains=search))

    data = []
    for lec in qs:
        c = Course.objects.filter(lecturer=lec)
        data.append({
            'user': lec,
            'course_count': c.count(),
            'active_courses': c.filter(is_active=True).count(),
            'total_students': Enrollment.objects.filter(course__lecturer=lec).values('student').distinct().count(),
        })

    context = {'lecturer_data': data, 'total': len(data), 'search': search}
    return render(request, 'admin_panel/lecturers.html', context)