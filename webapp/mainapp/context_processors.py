from .models import ChangeNotification
from .notifications import is_management_authority


def notification_counts(request):
    is_authority = is_management_authority(request.user)
    if not is_authority:
        return {
            'unread_notification_count': 0,
            'is_management_authority': False,
        }
    return {
        'is_management_authority': True,
        'unread_notification_count': ChangeNotification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).count(),
    }
