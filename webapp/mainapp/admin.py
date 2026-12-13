from django.contrib import admin
from django.urls import reverse

from .notifications import notify_authorities
from .models import (
    Booking,
    ChangeNotification,
    FinancialTransaction,
    Guest,
    RestaurantMenuItem,
    RestaurantOrder,
    RestaurantOrderItem,
    Rooms,
    RoomType,
)


class ChangeTrackedAdmin(admin.ModelAdmin):
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        action = 'updated' if change else 'added'
        opts = obj._meta
        notify_authorities(
            actor=request.user,
            summary=f'{opts.verbose_name.title()} {action}',
            details=f'{obj}; changed through the administration site.',
            link=reverse(f'admin:{opts.app_label}_{opts.model_name}_changelist'),
        )

    def delete_model(self, request, obj):
        label = f'{obj._meta.verbose_name.title()} deleted'
        details = f'{obj}; deleted through the administration site.'
        link = reverse(f'admin:{obj._meta.app_label}_{obj._meta.model_name}_changelist')
        super().delete_model(request, obj)
        notify_authorities(
            actor=request.user,
            summary=label,
            details=details,
            link=link,
        )

    def delete_queryset(self, request, queryset):
        objects = list(queryset)
        super().delete_queryset(request, queryset)
        for obj in objects:
            notify_authorities(
                actor=request.user,
                summary=f'{obj._meta.verbose_name.title()} deleted',
                details=f'{obj}; deleted through the administration site.',
                link=reverse(f'admin:{obj._meta.app_label}_{obj._meta.model_name}_changelist'),
            )


admin.site.register([
    Rooms,
    RoomType,
    Guest,
    Booking,
    FinancialTransaction,
    RestaurantMenuItem,
    RestaurantOrder,
    RestaurantOrderItem,
], ChangeTrackedAdmin)
admin.site.register(ChangeNotification)