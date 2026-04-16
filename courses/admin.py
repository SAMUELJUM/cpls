from django.contrib import admin
from .models import Course, Topic, Note, Enrollment, TopicProgress

@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ['code', 'title', 'lecturer', 'is_active', 'created_at']
    list_filter = ['is_active', 'lecturer']
    search_fields = ['code', 'title']

@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ['title', 'course', 'order_index', 'pass_threshold']
    list_filter = ['course']
    search_fields = ['title']
    ordering = ['course', 'order_index']

@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ['title', 'topic', 'uploaded_at']
    list_filter = ['topic__course']

@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ['student', 'course', 'enrolled_at', 'is_completed']
    list_filter = ['is_completed', 'course']
    search_fields = ['student__email', 'student__first_name']

@admin.register(TopicProgress)
class TopicProgressAdmin(admin.ModelAdmin):
    list_display = ['student', 'topic', 'is_unlocked', 'is_completed']
    list_filter = ['is_unlocked', 'is_completed', 'topic__course']