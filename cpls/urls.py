from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from dashboard import views as dashboard_views

# Set admin "View Site" URL
admin.site.site_url = '/panel/'


urlpatterns = [
    path('', dashboard_views.home, name='home'),
    path('admin/', admin.site.urls),
    path('panel/', include('admin_panel.urls')),
    path('allauth/', include('allauth.urls')),
    path('courses/', include('courses.urls')),
    path('quizzes/', include('quizzes.urls')),
    path('analytics/', include('analytics.urls')),
    path('notifications/', include('notifications.urls')),
    path('exams/', include('exams.urls')),
    path('dashboard/', include('dashboard.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
