from django.contrib import admin
from .models import StudentMetric, StudySession


@admin.register(StudentMetric)
class StudentMetricAdmin(admin.ModelAdmin):
    list_display = ['student', 'topic', 'current_retention_probability', 'needs_reminder', 'last_calculated']
    list_filter = ['topic__course', 'topic']
    search_fields = ['student__email', 'student__first_name', 'student__last_name']
    readonly_fields = ['initial_retention_probability', 'current_retention_probability', 'decay_constant']

    def needs_reminder(self, obj):
        return obj.needs_reminder()

    needs_reminder.boolean = True
    needs_reminder.short_description = 'Needs Reminder'


@admin.register(StudySession)
class StudySessionAdmin(admin.ModelAdmin):
    list_display = ['student', 'topic', 'start_time', 'duration_minutes']
    list_filter = ['topic__course', 'topic']
    search_fields = ['student__email']