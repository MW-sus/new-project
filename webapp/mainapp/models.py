from decimal import Decimal

from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator
from django.contrib.auth.models import User


class RoomType(models.Model):
    name = models.CharField(max_length=100, unique=True)
    price_per_night = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Rooms(models.Model):
    STATE_CHOICES = [
        ('open', 'Available'),
        ('occupied', 'Occupied'),
        ('maintenance', 'Maintenance'),
    ]
    type = models.ForeignKey(
        RoomType,
        on_delete=models.PROTECT,
        related_name='rooms',
    )
    name = models.CharField(max_length=5)
    state = models.CharField(max_length=100, choices=STATE_CHOICES, default='open')

    def __str__(self):
        return self.name
    

class Guest(models.Model):
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, null=True)
    other_name = models.CharField(max_length=100, null=True, blank=True)
    phone_number = models.CharField(max_length=12, null=True, blank=True)

    def __str__(self):
        return f'{self.first_name} {self.last_name}'


class Booking(models.Model):
    STATUS_CHOICE = [
        ('open', 'Opened To Be Booked'),
        ('reserved', 'Reserved'),
        ('checked_in', 'Checked in'),
        ('checked_out', 'Checked out'),
        ('maintenance', 'maintenance required'),
        ('canceled', 'Canceled')
    ]
    guest = models.ForeignKey(Guest, on_delete=models.PROTECT, related_name='booking')
    room = models.ForeignKey(Rooms, on_delete=models.PROTECT, related_name='booking')
    check_in_date = models.DateField()
    check_out_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICE, default='reserved')
    nightly_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    actual_check_out_date = models.DateField(null=True, blank=True)

    def __str__(self):
        return f'{self.guest} - {self.room} ({self.get_status_display()})'

    @property
    def billed_nights(self):
        end_date = self.actual_check_out_date or self.check_out_date
        return max(1, (end_date - self.check_in_date).days)

    @property
    def total_amount(self):
        return self.nightly_rate * self.billed_nights


class FinancialTransaction(models.Model):
    TYPE_CHOICES = [
        ('income', 'Income'),
        ('expense', 'Expense'),
    ]

    transaction_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    description = models.CharField(max_length=200)
    category = models.CharField(max_length=80)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    transaction_date = models.DateField(default=timezone.localdate)
    booking = models.ForeignKey(
        Booking,
        on_delete=models.SET_NULL,
        related_name='transactions',
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ['-transaction_date', '-pk']

    def __str__(self):
        return f'{self.get_transaction_type_display()}: {self.description}'


class RestaurantMenuItem(models.Model):
    CATEGORY_CHOICES = [
        ('starter', 'Starter'),
        ('main', 'Main course'),
        ('dessert', 'Dessert'),
        ('drink', 'Drink'),
        ('other', 'Other'),
    ]

    name = models.CharField(max_length=120, unique=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='main')
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    is_available = models.BooleanField(default=True)

    class Meta:
        ordering = ['category', 'name']

    def __str__(self):
        return self.name


class RestaurantOrder(models.Model):
    STATUS_CHOICES = [
        ('queued', 'Queued'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready'),
        ('served', 'Served'),
        ('cancelled', 'Cancelled'),
    ]

    guest_name = models.CharField(max_length=120)
    room = models.ForeignKey(
        Rooms,
        on_delete=models.SET_NULL,
        related_name='restaurant_orders',
        null=True,
        blank=True,
    )
    notes = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='queued')
    placed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['placed_at', 'pk']

    def __str__(self):
        return f'Kitchen order #{self.pk} for {self.guest_name}'

    @property
    def total(self):
        return sum(
            (line.unit_price * line.quantity for line in self.items.all()),
            start=Decimal('0.00'),
        )


class RestaurantOrderItem(models.Model):
    order = models.ForeignKey(
        RestaurantOrder,
        on_delete=models.CASCADE,
        related_name='items',
    )
    menu_item = models.ForeignKey(
        RestaurantMenuItem,
        on_delete=models.PROTECT,
        related_name='order_lines',
    )
    quantity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ['pk']

    def __str__(self):
        return f'{self.quantity} × {self.menu_item}'


class ChangeNotification(models.Model):
    recipient = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='hotel_notifications',
    )
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name='hotel_changes',
        null=True,
        blank=True,
    )
    summary = models.CharField(max_length=250)
    details = models.TextField(blank=True)
    link = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    @property
    def is_read(self):
        return self.read_at is not None

    def __str__(self):
        return f'{self.summary} → {self.recipient}'