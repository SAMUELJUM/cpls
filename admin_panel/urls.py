from django.urls import path
from . import views

app_name = 'admin_panel'

urlpatterns = [
    path('',                              views.home,          name='home'),
    path('users/',                        views.users,         name='users'),
    path('users/<int:pk>/',               views.user_detail,   name='user_detail'),
    path('users/<int:pk>/toggle/',        views.user_toggle,   name='user_toggle'),
    path('users/<int:pk>/role/',          views.user_role,     name='user_role'),
    path('courses/',                      views.courses,       name='courses'),
    path('courses/<int:pk>/toggle/',      views.course_toggle, name='course_toggle'),
    path('lecturers/',                    views.lecturers,     name='lecturers'),
]