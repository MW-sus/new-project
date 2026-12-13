import logging
from functools import wraps
from smtplib import SMTPException

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from autent.models import Employee
from .models import ChangeNotification

logger = logging.getLogger(__name__)


def is_management_authority(user, manager_employee_ids=None):
    if not user.is_authenticated or not user.is_active:
        return False
    if (
        user.is_superuser
        or user.has_perm('autent.add_employee')
        or any(group.name.casefold() == 'manager' for group in user.groups.all())
    ):
        return True
    if manager_employee_ids is not None:
        return user.pk in manager_employee_ids
    return Employee.objects.filter(name=user, field__name__iexact='manager').exists()


def management_required(view_func):
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        if not is_management_authority(request.user):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapped_view


def notify_authorities(*, actor, summary, details='', link=''):
    user_model = get_user_model()
    manager_employee_ids = set(
        Employee.objects.filter(field__name__iexact='manager').values_list('name_id', flat=True)
    )
    recipients = [
        user for user in user_model.objects.filter(is_active=True).prefetch_related(
            'groups__permissions',
            'user_permissions',
        )
        if is_management_authority(user, manager_employee_ids)
    ]
    if not recipients:
        logger.warning('No management-permission users available for notification: %s', summary)
        return

    ChangeNotification.objects.bulk_create([
        ChangeNotification(
            recipient=recipient,
            actor=actor,
            summary=summary,
            details=details,
            link=link[:255],
        )
        for recipient in recipients
    ])
    recipient_emails = [recipient.email for recipient in recipients if recipient.email]
    if not recipient_emails:
        logger.warning('No management-permission users have email addresses for: %s', summary)
        return

    actor_name = actor.get_full_name() or actor.get_username()
    changed_at = timezone.localtime().strftime('%Y-%m-%d %H:%M %Z')
    body = (
        f'{summary}\n\nChanged by: {actor_name}\nChanged at: {changed_at}\n'
        f'{details}\n\nRelated page: {link}'
    )

    def send_notifications():
        for email_address in recipient_emails:
            try:
                send_mail(
                    subject=f'Hotel update: {summary}',
                    message=body,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[email_address],
                    fail_silently=False,
                )
            except (OSError, SMTPException):
                logger.exception(
                    'Could not email hotel change notification to %s for %s',
                    email_address,
                    summary,
                )

    transaction.on_commit(send_notifications)
