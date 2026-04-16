from allauth.account.adapter import DefaultAccountAdapter
from django.urls import reverse
from django.contrib.auth import logout
from django.contrib import messages
from django.shortcuts import resolve_url
import logging

logger = logging.getLogger(__name__)


class CustomAccountAdapter(DefaultAccountAdapter):

    def add_message(self, request, level, message_template, message_context=None, extra_tags=''):
        """Block allauth's built-in 'signed in' and 'signed out' messages."""
        blocked = [
            'account/messages/logged_in.txt',
            'account/messages/logged_out.txt',
        ]
        if message_template in blocked:
            return  # swallow it — we add our own messages instead
        super().add_message(request, level, message_template, message_context, extra_tags)

    def get_login_redirect_url(self, request):
        """After login — route to correct dashboard by role."""
        if not request.user.is_authenticated:
            return resolve_url('/')
        try:
            if request.user.is_superuser or request.user.is_staff:
                return reverse('admin_panel:home')
            if hasattr(request.user, 'role'):
                if request.user.role == 'LECTURER':
                    return reverse('dashboard:lecturer_home')
                elif request.user.role == 'STUDENT':
                    return reverse('dashboard:student_home')
            return reverse('dashboard:home')
        except Exception as e:
            logger.error(f"Redirect error: {str(e)}")
            return resolve_url('/')

    def get_signup_redirect_url(self, request):
        """After signup — log out and redirect to login with correct message."""
        logout(request)
        messages.success(
            request,
            'Account created successfully! Please sign in with your credentials.'
        )
        return reverse('account_login')

    def save_user(self, request, user, form, commit=True):
        user = super().save_user(request, user, form, commit=False)
        role = form.data.get('role', 'STUDENT')
        valid_roles = ['STUDENT', 'LECTURER']
        user.role = role if role in valid_roles else 'STUDENT'
        if commit:
            user.save()
        logger.info(f"New user: {user.email}, role: {user.role}")
        return user