from django.urls import path
from . import views



app_name = 'dashboard'

urlpatterns = [
    path('', views.home, name='home'),
    path('lecturer/', views.lecturer_home, name='lecturer_home'),
    path('courses/', views.lecturer_courses, name='lecturer_courses'),
    path('courses/create/', views.create_course, name='create_course'),
    path('courses/<int:pk>/', views.course_detail, name='course_detail'),
    path('courses/<int:pk>/edit/', views.course_edit, name='course_edit'),
    path('courses/<int:pk>/analytics/', views.course_analytics, name='course_analytics'),
    path('quiz/build/', views.quiz_builder, name='quiz_builder'),
    path('exam/build/', views.exam_builder, name='exam_builder'),
    path('notes/upload/', views.upload_notes, name='upload_notes'),
    path('analytics/', views.lecturer_analytics, name='lecturer_analytics'),
    path('students/', views.student_list, name='student_list'),
    path('students/<int:pk>/', views.student_detail, name='student_detail'),
    path('retention/', views.retention_charts, name='retention_charts'),

    # Student URLs
    path('student/', views.student_home, name='student_home'),
    path('student/my-courses/', views.my_courses, name='my_courses'),
    path('student/enrol/<int:course_pk>/', views.enrol_course, name='enrol_course'),
    path('student/browse-courses/', views.browse_courses, name='browse_courses'),
    path('student/course/<int:pk>/', views.course_study, name='course_study'),
    path('student/course/<int:course_pk>/topic/<int:pk>/', views.topic_study, name='topic_study'),
    path('student/topic/<int:topic_pk>/take-quiz/', views.take_quiz, name='take_quiz'),
    path('student/topic/<int:topic_pk>/submit-quiz/', views.submit_quiz, name='submit_quiz'),
    path('student/quiz-result/<int:attempt_id>/', views.quiz_result, name='quiz_result'),
    path('student/course/<int:course_pk>/take-exam/', views.take_exam, name='take_exam'),
    path('student/my-progress/', views.my_progress, name='my_progress'),
    path('student/my-quizzes/', views.my_quizzes, name='my_quizzes'),
    path('api/get-topics/', views.get_topics_for_course, name='get_topics'),
    path('student/my-exams/', views.my_exams, name='my_exams'),

    # Shared URLs
    path('notifications/', views.notifications, name='notifications'),
    path('settings/', views.account_settings, name='account_settings'),
]


