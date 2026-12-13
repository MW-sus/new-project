from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import permission_required, login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Prefetch, Q, Sum
from django.shortcuts import get_object_or_404, render, redirect
from django.utils import timezone
from django.urls import reverse
from .forms import (
    BookingForm,
    FinancialTransactionForm,
    GuestForm,
    RoomForm,
    RoomTypeForm,
    RoomTypeRateForm,
    RestaurantMenuItemForm,
    RestaurantOrderForm,
    RestaurantOrderItemFormSet,
)
from .models import (
    Booking,
    FinancialTransaction,
    Guest,
    RestaurantMenuItem,
    RestaurantOrder,
    RestaurantOrderItem,
    Rooms,
    RoomType,
    ChangeNotification,
)
from .notifications import management_required, notify_authorities
from autent.models import Employee
from django.views.generic import CreateView
from django.http import JsonResponse, HttpResponseBadRequest
from datetime import date, timedelta


@login_required
def index2(request):
    if request.method == 'POST':
        form = RoomForm(request.POST)
        if form.is_valid():
            room = form.save()
            notify_authorities(
                actor=request.user,
                summary=f'Room {room.name} added',
                details=f'Room type: {room.type.name}; status: {room.get_state_display()}.',
                link=reverse('room_detail', args=[room.pk]),
            )
            messages.success(request, 'Room added successfully.')
            return redirect('reception')
    else:
        form = RoomForm()
    occupied_bookings = Booking.objects.filter(status='checked_in').select_related('guest')
    rooms = Rooms.objects.prefetch_related(
        Prefetch(
            'booking',
            queryset=occupied_bookings.order_by('-check_in_date'),
            to_attr='active_bookings',
        )
    ).order_by('name')
    context = {
        'rooms': rooms,
        'room_form': form,
        'standard': Rooms.objects.filter(type__name='Standard').count(),
        'standardplus': Rooms.objects.filter(type__name='Standardplus').count(),
        'chalet': Rooms.objects.filter(type__name='Chalet').count(),
        'executive': Rooms.objects.filter(type__name='Executive').count(),
        'available_count': Rooms.objects.filter(state='open').exclude(
            booking__status='checked_in'
        ).distinct().count(),
        'occupied_count': occupied_bookings.count(),
    }
    return render(request, 'reception.html', context)


@login_required
def room_detail(request, room_id):
    room = get_object_or_404(Rooms, pk=room_id)
    current_booking = Booking.objects.filter(
        room=room, status='checked_in'
    ).select_related('guest').order_by('-check_in_date').first()
    history = Booking.objects.filter(room=room).select_related('guest').order_by('-check_in_date')
    return render(request, 'room_detail.html', {
        'room': room,
        'current_booking': current_booking,
        'history': history,
        'today': timezone.localdate(),
    })


@login_required
def room_types(request):
    if request.method == 'POST':
        room_type_id = request.POST.get('room_type_id')
        instance = get_object_or_404(RoomType, pk=room_type_id) if room_type_id else None
        form_class = RoomTypeRateForm if instance else RoomTypeForm
        form = form_class(request.POST, instance=instance)
        if form.is_valid():
            room_type = form.save()
            change = 'updated' if instance else 'created'
            notify_authorities(
                actor=request.user,
                summary=f'Room type {room_type.name} {change}',
                details=f'Nightly rate: {room_type.price_per_night}.',
                link=reverse('room_types'),
            )
            messages.success(request, 'Room type pricing saved.')
            return redirect('room_types')
    else:
        form = RoomTypeForm()
    editing_type_id = request.POST.get('room_type_id', '') if request.method == 'POST' else ''
    existing_type_forms = []
    for room_type in RoomType.objects.all().prefetch_related('rooms'):
        if editing_type_id and str(room_type.pk) == editing_type_id and not form.is_valid():
            rate_form = form
        else:
            rate_form = RoomTypeRateForm(instance=room_type)
        existing_type_forms.append((room_type, rate_form))
    return render(request, 'room_types.html', {
        'form': form,
        'existing_type_forms': existing_type_forms,
    })


@login_required
def check_in_booking(request, booking_id):
    if request.method != 'POST':
        return redirect('bookings')
    booking = get_object_or_404(Booking.objects.select_related('room'), pk=booking_id)
    if booking.status != 'reserved':
        messages.error(request, 'Only reserved bookings can be checked in.')
        return redirect('bookings')
    if booking.room.state == 'maintenance':
        messages.error(request, 'A room under maintenance cannot be checked in.')
        return redirect('bookings')
    if Booking.objects.filter(room=booking.room, status='checked_in').exclude(pk=booking.pk).exists():
        messages.error(request, 'This room already has a checked-in guest.')
        return redirect('bookings')
    booking.status = 'checked_in'
    booking.room.state = 'occupied'
    with transaction.atomic():
        booking.save(update_fields=['status'])
        booking.room.save(update_fields=['state'])
        notify_authorities(
            actor=request.user,
            summary=f'{booking.guest} checked in to room {booking.room}',
            details=f'Reservation #{booking.pk}; scheduled check-out {booking.check_out_date}.',
            link=reverse('room_detail', args=[booking.room_id]),
        )
    messages.success(request, f'{booking.guest} checked in to room {booking.room}.')
    return redirect('room_detail', room_id=booking.room_id)


@login_required
def check_out_booking(request, booking_id):
    if request.method != 'POST':
        return redirect('bookings')
    booking = get_object_or_404(Booking.objects.select_related('room', 'guest'), pk=booking_id)
    checkout_value = request.POST.get('actual_check_out_date', '')
    try:
        actual_checkout = date.fromisoformat(checkout_value)
    except ValueError:
        messages.error(request, 'Enter a valid check-out date.')
        return redirect('room_detail', room_id=booking.room_id)
    if booking.status != 'checked_in' or actual_checkout <= booking.check_in_date:
        messages.error(request, 'Check-out date must be after check-in for an active stay.')
        return redirect('room_detail', room_id=booking.room_id)
    booking.status = 'checked_out'
    booking.actual_check_out_date = actual_checkout
    has_other_occupant = Booking.objects.filter(
        room=booking.room,
        status='checked_in',
    ).exclude(pk=booking.pk).exists()
    booking.room.state = 'occupied' if has_other_occupant else 'open'
    with transaction.atomic():
        booking.save(update_fields=['status', 'actual_check_out_date'])
        booking.room.save(update_fields=['state'])
        notify_authorities(
            actor=request.user,
            summary=f'{booking.guest} checked out of room {booking.room}',
            details=(
                f'Reservation #{booking.pk}; actual check-out {actual_checkout}; '
                f'stay total {booking.total_amount}.'
            ),
            link=reverse('receipt', args=[booking.pk]),
        )
    messages.success(request, f'{booking.guest} checked out. You can now print their receipt.')
    return redirect('receipt', booking_id=booking.pk)


@login_required
def extend_booking(request, booking_id):
    if request.method != 'POST':
        return redirect('bookings')
    booking = get_object_or_404(Booking.objects.select_related('room'), pk=booking_id)
    try:
        new_checkout = date.fromisoformat(request.POST.get('check_out_date', ''))
    except ValueError:
        messages.error(request, 'Enter a valid new check-out date.')
        return redirect('room_detail', room_id=booking.room_id)
    if booking.status not in ('reserved', 'checked_in') or new_checkout <= booking.check_in_date:
        messages.error(request, 'Enter a valid check-out date for an active booking.')
        return redirect('room_detail', room_id=booking.room_id)
    if new_checkout <= booking.check_out_date:
        messages.error(request, 'The new check-out date must extend the current stay.')
        return redirect('room_detail', room_id=booking.room_id)
    conflicts = Booking.objects.filter(
        room=booking.room,
        status__in=['reserved', 'checked_in'],
        check_in_date__lt=new_checkout,
        check_out_date__gt=booking.check_out_date,
    ).exclude(pk=booking.pk)
    if conflicts.exists():
        messages.error(request, 'That extension overlaps another booking for this room.')
        return redirect('room_detail', room_id=booking.room_id)
    old_checkout = booking.check_out_date
    booking.check_out_date = new_checkout
    with transaction.atomic():
        booking.save(update_fields=['check_out_date'])
        notify_authorities(
            actor=request.user,
            summary=f'Stay extended for {booking.guest}',
            details=f'Room {booking.room}; check-out changed from {old_checkout} to {new_checkout}.',
            link=reverse('room_detail', args=[booking.room_id]),
        )
    messages.success(request, 'Stay extended. The updated reservation total is reflected on the receipt.')
    return redirect('room_detail', room_id=booking.room_id)


@login_required
def receipt(request, booking_id):
    booking = get_object_or_404(
        Booking.objects.select_related('guest', 'room'),
        pk=booking_id,
    )
    paid = booking.transactions.filter(transaction_type='income').aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    return render(request, 'receipt.html', {
        'booking': booking,
        'paid': paid,
        'balance': booking.total_amount - paid,
        'today': timezone.localdate(),
    })


@login_required
def accounting(request):
    if request.method == 'POST':
        form = FinancialTransactionForm(request.POST)
        if form.is_valid():
            entry = form.save()
            notify_authorities(
                actor=request.user,
                summary=f'{entry.get_transaction_type_display()} recorded: {entry.description}',
                details=f'Amount: {entry.amount}; category: {entry.category}.',
                link=reverse('accounting'),
            )
            messages.success(request, 'Financial transaction recorded.')
            return redirect('accounting')
    else:
        form = FinancialTransactionForm()
    totals = FinancialTransaction.objects.aggregate(
        income=Sum('amount', filter=Q(transaction_type='income')),
        expenses=Sum('amount', filter=Q(transaction_type='expense')),
    )
    income = totals['income'] or Decimal('0.00')
    expenses = totals['expenses'] or Decimal('0.00')
    return render(request, 'accounting.html', {
        'form': form,
        'transactions': FinancialTransaction.objects.select_related('booking__guest'),
        'income': income,
        'expenses': expenses,
        'net': income - expenses,
    })

@login_required
@permission_required('autent.add_employee', raise_exception=True)
def manager(request):
    context = {
        'employees' : Employee.objects.all(),
        'users' : User.objects.all(),
    }
    return render(request, 'manager.html', context)

class CreateEmployee(CreateView):
    model = Employee
    fields = ['name', 'field']
    template_name = 'newEmployee.html'
    success_url = '/manage_staff/'

    def form_valid(self, form):
        response = super().form_valid(form)
        notify_authorities(
            actor=self.request.user,
            summary=f'Employee access added for {self.object.name}',
            details=f'Employee ID #{self.object.pk}.',
            link=reverse('manage_staff'),
        )
        return response


@login_required
def ceo(request):
    return render(request, 'ceo.html')

@login_required
def restaurant(request):
    if request.method == 'POST' and request.POST.get('action') == 'add_menu_item':
        menu_form = RestaurantMenuItemForm(request.POST, prefix='menu')
        order_form = RestaurantOrderForm()
        item_formset = RestaurantOrderItemFormSet(prefix='items')
        if menu_form.is_valid():
            item = menu_form.save()
            notify_authorities(
                actor=request.user,
                summary=f'Menu item added: {item.name}',
                details=f'Category: {item.get_category_display()}; price: {item.price}.',
                link=reverse('restaurant'),
            )
            messages.success(request, 'Menu item added.')
            return redirect('restaurant')
    elif request.method == 'POST':
        menu_form = RestaurantMenuItemForm(prefix='menu')
        order_form = RestaurantOrderForm(request.POST, prefix='order')
        item_formset = RestaurantOrderItemFormSet(
            request.POST,
            prefix='items',
        )
        if order_form.is_valid() and item_formset.is_valid():
            with transaction.atomic():
                order = order_form.save()
                for item_form in item_formset.forms:
                    item_data = getattr(item_form, 'cleaned_data', {})
                    menu_item = item_data.get('menu_item')
                    if menu_item:
                        RestaurantOrderItem.objects.create(
                            order=order,
                            menu_item=menu_item,
                            quantity=item_data['quantity'],
                            unit_price=menu_item.price,
                        )
                notify_authorities(
                    actor=request.user,
                    summary=f'Kitchen order #{order.pk} placed',
                    details=(
                        f'Guest: {order.guest_name}; room: {order.room or "not assigned"}; '
                        f'total: {order.total}.'
                    ),
                    link=reverse('restaurant'),
                )
            messages.success(request, f'Kitchen order #{order.pk} sent to the queue.')
            return redirect('restaurant')
    else:
        menu_form = RestaurantMenuItemForm(prefix='menu')
        order_form = RestaurantOrderForm(prefix='order')
        item_formset = RestaurantOrderItemFormSet(prefix='items')

    orders = list(
        RestaurantOrder.objects.select_related('room').prefetch_related(
            'items__menu_item'
        )[:60]
    )
    active_orders = [
        order for order in orders
        if order.status in ('queued', 'preparing', 'ready')
    ]
    return render(request, 'restaurant.html', {
        'menu_form': menu_form,
        'order_form': order_form,
        'item_formset': item_formset,
        'menu_items': RestaurantMenuItem.objects.all(),
        'available_items': RestaurantMenuItem.objects.filter(is_available=True),
        'rooms': Rooms.objects.all().order_by('name'),
        'orders': orders,
        'active_orders': active_orders,
        'completed_orders': [order for order in orders if order.status in ('served', 'cancelled')][:10],
        'kitchen_columns': [
            {
                'status': status,
                'label': label,
                'count': sum(order.status == status for order in active_orders),
            }
            for status, label in [
                ('queued', 'Queued'),
                ('preparing', 'Preparing'),
                ('ready', 'Ready'),
            ]
        ],
        'served_today_count': RestaurantOrder.objects.filter(
            status='served',
            placed_at__date=timezone.localdate(),
        ).count(),
    })


@login_required
def toggle_restaurant_menu_item(request, item_id):
    if request.method != 'POST':
        return redirect('restaurant')
    item = get_object_or_404(RestaurantMenuItem, pk=item_id)
    item.is_available = not item.is_available
    item.save(update_fields=['is_available'])
    notify_authorities(
        actor=request.user,
        summary=f'Menu item {item.name} marked {"available" if item.is_available else "unavailable"}',
        details=f'Current price: {item.price}.',
        link=reverse('restaurant'),
    )
    messages.success(
        request,
        f'{item.name} is now {"available" if item.is_available else "unavailable"}.',
    )
    return redirect('restaurant')


@login_required
def update_restaurant_order_status(request, order_id):
    if request.method != 'POST':
        return redirect('restaurant')
    order = get_object_or_404(RestaurantOrder, pk=order_id)
    next_status = request.POST.get('status')
    allowed_transitions = {
        'queued': {'preparing', 'cancelled'},
        'preparing': {'ready', 'cancelled'},
        'ready': {'served'},
    }
    if next_status not in allowed_transitions.get(order.status, set()):
        messages.error(request, 'That kitchen order status change is not allowed.')
        return redirect('restaurant')
    previous_status = order.get_status_display()
    order.status = next_status
    order.save(update_fields=['status'])
    notify_authorities(
        actor=request.user,
        summary=f'Kitchen order #{order.pk} status changed',
        details=f'{previous_status} → {order.get_status_display()}; guest: {order.guest_name}.',
        link=reverse('restaurant'),
    )
    messages.success(request, f'Kitchen order #{order.pk} marked {order.get_status_display().lower()}.')
    return redirect('restaurant')


@login_required
def manage_guest(request):
    if request.method == 'POST':
        form = GuestForm(request.POST)
        if form.is_valid():
            guest = form.save()
            notify_authorities(
                actor=request.user,
                summary=f'Guest profile created: {guest}',
                details=f'Guest ID #{guest.pk}.',
                link=reverse('manage_guest'),
            )
            messages.success(request, 'Guest profile created.')
            return redirect('manage_guest')
    else:
        form = GuestForm()
    return render(request, 
        'manage_guest.html', {
            'form': form,
            'guests': Guest.objects.all().order_by('-id'),
            "today": timezone.localdate()}
    )


@login_required
def grid_data(request):
    try:
        start = date.fromisoformat(request.GET["start"])
    except (KeyError, ValueError):
        return HttpResponseBadRequest("start=YYYY-MM-DD is required")
    end = start + timedelta(days=7)

    rooms = Rooms.objects.select_related("type").order_by("type__name", "name")
    bookings = (
        Booking.objects
        .filter(
            status__in=["reserved", "checked_in", "checked_out"],
            check_in_date__lt=end,
            check_out_date__gt=start,
        )
        .select_related("room", "guest")
    )

    return JsonResponse({
        "rooms": [
            {"number": r.name, "type": r.type.name, "group": r.type.name}
            for r in rooms
        ],
        "stays": [
            {
                "room": b.room.name,
                "guest": str(b.guest),
                "start": b.check_in_date.isoformat(),
                "end": (b.actual_check_out_date or b.check_out_date).isoformat(),
                "maint": False,
            }
            for b in bookings
        ],
    })

@login_required
def bookings(request):
    if request.method == 'POST':
        form = BookingForm(request.POST)
        if form.is_valid():
            booking = form.save(commit=False)
            booking.nightly_rate = booking.room.type.price_per_night
            booking.save()
            notify_authorities(
                actor=request.user,
                summary=f'Reservation created for {booking.guest}',
                details=(
                    f'Room {booking.room}; {booking.check_in_date} to {booking.check_out_date}; '
                    f'rate {booking.nightly_rate} per night.'
                ),
                link=reverse('receipt', args=[booking.pk]),
            )
            messages.success(request, 'Booking saved successfully.')
            return redirect('bookings')
    else:
        form = BookingForm()
    return render(request, 'manage_guest.html', {
        'form': GuestForm(),
        'booking_form': form,
        'guests': Guest.objects.all().order_by('-id'),
        'bookings': Booking.objects.select_related('guest', 'room').order_by('-id'),
        'show_booking': True,
    })

@login_required
def dashboard(request):
    context = {
        'room_count': Rooms.objects.count(),
        'guest_count': Guest.objects.count(),
        'booking_count': Booking.objects.filter(status__in=['reserved', 'checked_in']).count(),
        'available_count': Rooms.objects.filter(state='open').count(),
        'recent_bookings': Booking.objects.select_related('guest', 'room').order_by('-id')[:5],
        'income': FinancialTransaction.objects.filter(transaction_type='income').aggregate(total=Sum('amount'))['total'] or Decimal('0.00'),
    }
    return render(request, 'dashboard.html', context)


@login_required
@management_required
def notifications(request):
    if request.method == 'POST' and request.POST.get('action') == 'mark_all_read':
        ChangeNotification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).update(read_at=timezone.now())
        messages.success(request, 'All notifications marked as read.')
        return redirect('notifications')
    return render(request, 'notifications.html', {
        'notifications': ChangeNotification.objects.filter(
            recipient=request.user,
        ).select_related('actor')[:100],
        'unread_notification_count': ChangeNotification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).count(),
    })


@login_required
@management_required
def mark_notification_read(request, notification_id):
    if request.method != 'POST':
        return redirect('notifications')
    notification = get_object_or_404(
        ChangeNotification,
        pk=notification_id,
        recipient=request.user,
    )
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=['read_at'])
    if notification.link:
        return redirect(notification.link)
    return redirect('notifications')


@login_required
@permission_required('autent.add_employee', raise_exception=True)
def manage_staff(request):
    context = {
            'employees' : Employee.objects.all(),
        }
    return render(request, 'manage_staff.html', context)
