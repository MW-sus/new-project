from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from .models import (
    Booking,
    FinancialTransaction,
    Guest,
    RestaurantMenuItem,
    RestaurantOrder,
    RestaurantOrderItem,
    RoomType,
    Rooms,
)


class GuestForm(forms.ModelForm):
    class Meta:
        model = Guest
        fields = ['first_name', 'last_name', 'other_name', 'phone_number']


class BookingForm(forms.ModelForm):
    class Meta:
        model = Booking
        fields = ['guest', 'room', 'check_in_date', 'check_out_date']
        widgets = {
            'check_in_date': forms.DateInput(attrs={'type': 'date'}),
            'check_out_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        check_in = cleaned_data.get('check_in_date')
        check_out = cleaned_data.get('check_out_date')
        room = cleaned_data.get('room')
        if check_in and check_out and check_out <= check_in:
            self.add_error('check_out_date', 'Check-out must be after check-in.')
        if room and check_in and check_out:
            conflicts = Booking.objects.filter(
                room=room,
                status__in=['reserved', 'checked_in'],
                check_in_date__lt=check_out,
                check_out_date__gt=check_in,
            )
            if conflicts.exists():
                self.add_error('room', 'This room is already booked for those dates.')
            if room.state == 'maintenance':
                self.add_error('room', 'This room is under maintenance.')
        return cleaned_data


class RoomForm(forms.ModelForm):
    class Meta:
        model = Rooms
        fields = ['name', 'type', 'state']


class RoomTypeForm(forms.ModelForm):
    class Meta:
        model = RoomType
        fields = ['name', 'price_per_night']


class RoomTypeRateForm(forms.ModelForm):
    class Meta:
        model = RoomType
        fields = ['price_per_night']


class FinancialTransactionForm(forms.ModelForm):
    class Meta:
        model = FinancialTransaction
        fields = [
            'transaction_type',
            'description',
            'category',
            'amount',
            'transaction_date',
            'booking',
        ]
        widgets = {
            'transaction_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0:
            raise forms.ValidationError('Amount must be greater than zero.')
        return amount

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('transaction_type') == 'expense' and cleaned_data.get('booking'):
            self.add_error('booking', 'Only income can be linked to a guest booking.')
        return cleaned_data


class RestaurantMenuItemForm(forms.ModelForm):
    class Meta:
        model = RestaurantMenuItem
        fields = ['name', 'category', 'price']


class RestaurantOrderForm(forms.ModelForm):
    class Meta:
        model = RestaurantOrder
        fields = ['guest_name', 'room', 'notes']
        widgets = {
            'notes': forms.TextInput(attrs={'placeholder': 'Allergies or kitchen instructions'}),
        }


class RestaurantOrderItemForm(forms.ModelForm):
    class Meta:
        model = RestaurantOrderItem
        fields = ['menu_item', 'quantity']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['menu_item'].queryset = RestaurantMenuItem.objects.filter(is_available=True)


class BaseRestaurantOrderItemFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if not any(
            form.cleaned_data.get('menu_item')
            for form in self.forms
            if hasattr(form, 'cleaned_data')
        ):
            raise ValidationError('Add at least one menu item to the order.')


RestaurantOrderItemFormSet = inlineformset_factory(
    RestaurantOrder,
    RestaurantOrderItem,
    form=RestaurantOrderItemForm,
    formset=BaseRestaurantOrderItemFormSet,
    fields=['menu_item', 'quantity'],
    extra=3,
    max_num=12,
    validate_max=True,
)
