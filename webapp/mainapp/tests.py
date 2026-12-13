from decimal import Decimal

from django.contrib.auth.models import Group, Permission, User
from django.core import mail
from django.test import TestCase
from django.test.utils import override_settings

from autent.models import Employee
from .forms import BookingForm
from .models import (
    Booking,
    FinancialTransaction,
    Guest,
    RestaurantMenuItem,
    RestaurantOrder,
    RestaurantOrderItem,
    Rooms,
    RoomType,
)


class HotelWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='frontdesk', password='test-pass-123')
        self.client.force_login(self.user)
        self.guest = Guest.objects.create(
            first_name='Avery',
            last_name='Guest',
            phone_number='5550100',
        )
        self.room_type = RoomType.objects.create(name='Standard', price_per_night=Decimal('125.00'))
        self.room = Rooms.objects.create(name='A1', type=self.room_type)

    def create_booking(self, **overrides):
        values = {
            'guest': self.guest.pk,
            'room': self.room.pk,
            'check_in_date': '2026-12-10',
            'check_out_date': '2026-12-14',
        }
        values.update(overrides)
        return self.client.post('/bookings/', values)

    def test_booking_rate_snapshot_room_details_and_early_checkout_receipt(self):
        response = self.create_booking()
        self.assertRedirects(response, '/bookings/')
        booking = Booking.objects.get()
        self.assertEqual(booking.nightly_rate, Decimal('125.00'))

        response = self.client.post(
            '/room-types/',
            {'room_type_id': self.room_type.pk, 'price_per_night': '200.00'},
        )
        self.assertRedirects(response, '/room-types/')
        self.room_type.refresh_from_db()
        self.assertEqual(self.room_type.price_per_night, Decimal('200.00'))
        self.client.post(f'/bookings/{booking.pk}/check-in/')
        response = self.client.get(f'/rooms/{self.room.pk}/')
        self.assertContains(response, 'Avery Guest')
        self.assertContains(response, 'Extend check-out to')
        self.assertContains(self.client.get('/reception/'), f'/rooms/{self.room.pk}/')

        response = self.client.post(
            f'/bookings/{booking.pk}/check-out/',
            {'actual_check_out_date': '2026-12-12'},
        )
        self.assertRedirects(response, f'/bookings/{booking.pk}/receipt/')
        booking.refresh_from_db()
        self.assertEqual(booking.status, 'checked_out')
        self.assertEqual(booking.billed_nights, 2)
        self.assertEqual(booking.total_amount, Decimal('250.00'))
        self.assertContains(self.client.get(f'/bookings/{booking.pk}/receipt/'), '250.00')
        self.room.refresh_from_db()
        self.assertEqual(self.room.state, 'open')

    def test_room_type_rate_is_shared_and_snapshotted_when_a_booking_is_created(self):
        another_room = Rooms.objects.create(name='A2', type=self.room_type)
        self.assertContains(self.client.get('/room-types/'), 'Standard')
        response = self.client.post('/room-types/', {
            'room_type_id': self.room_type.pk,
            'price_per_night': '300.00',
        })
        self.assertRedirects(response, '/room-types/')
        self.room_type.refresh_from_db()
        self.assertEqual(self.room.type.price_per_night, Decimal('300.00'))
        self.assertEqual(another_room.type.price_per_night, Decimal('300.00'))
        self.assertContains(self.client.get('/reception/'), '300.00')

        response = self.client.post('/bookings/', {
            'guest': self.guest.pk,
            'room': another_room.pk,
            'check_in_date': '2026-12-10',
            'check_out_date': '2026-12-12',
        })
        self.assertRedirects(response, '/bookings/')
        booking = Booking.objects.get()
        self.assertEqual(booking.nightly_rate, Decimal('300.00'))
    def test_extension_updates_estimate_and_rejects_overlapping_reservation(self):
        self.create_booking()
        booking = Booking.objects.get()
        self.client.post(f'/bookings/{booking.pk}/check-in/')
        Booking.objects.create(
            guest=self.guest,
            room=self.room,
            check_in_date='2026-12-15',
            check_out_date='2026-12-18',
            nightly_rate=Decimal('125.00'),
        )
        response = self.client.post(
            f'/bookings/{booking.pk}/extend/',
            {'check_out_date': '2026-12-16'},
        )
        self.assertRedirects(response, f'/rooms/{self.room.pk}/')
        booking.refresh_from_db()
        self.assertEqual(booking.check_out_date.isoformat(), '2026-12-14')

        response = self.client.post(
            f'/bookings/{booking.pk}/extend/',
            {'check_out_date': '2026-12-15'},
        )
        self.assertRedirects(response, f'/rooms/{self.room.pk}/')
        booking.refresh_from_db()
        self.assertEqual(booking.check_out_date.isoformat(), '2026-12-15')
        self.assertEqual(booking.total_amount, Decimal('625.00'))

        conflict_form = BookingForm(data={
            'guest': self.guest.pk,
            'room': self.room.pk,
            'check_in_date': '2026-12-15',
            'check_out_date': '2026-12-18',
        })
        self.assertFalse(conflict_form.is_valid())
        self.assertIn('room', conflict_form.errors)

    def test_accounting_entries_update_totals_and_linked_receipt_balance(self):
        booking = Booking.objects.create(
            guest=self.guest,
            room=self.room,
            check_in_date='2026-12-10',
            check_out_date='2026-12-12',
            nightly_rate=Decimal('125.00'),
        )
        response = self.client.post('/accounting/', {
            'transaction_type': 'income',
            'description': 'Guest deposit',
            'category': 'Room payment',
            'amount': '50.00',
            'transaction_date': '2026-12-10',
            'booking': booking.pk,
        })
        self.assertRedirects(response, '/accounting/')
        response = self.client.post('/accounting/', {
            'transaction_type': 'expense',
            'description': 'Laundry',
            'category': 'Operations',
            'amount': '12.50',
            'transaction_date': '2026-12-10',
            'booking': '',
        })
        self.assertRedirects(response, '/accounting/')
        response = self.client.get('/accounting/')
        self.assertContains(response, '50.00')
        self.assertContains(response, '12.50')
        self.assertContains(response, '37.50')
        self.assertEqual(booking.transactions.count(), 1)
        self.assertEqual(FinancialTransaction.objects.count(), 2)
        receipt_response = self.client.get(f'/bookings/{booking.pk}/receipt/')
        self.assertContains(receipt_response, '250.00')
        self.assertContains(receipt_response, '50.00')
        self.assertContains(receipt_response, '200.00')
        self.assertContains(receipt_response, 'Balance due')

    def test_staff_navigation_and_management_require_the_correct_permission(self):
        response = self.client.get('/manager/')
        self.assertEqual(response.status_code, 403)
        permission = Permission.objects.get(
            content_type__app_label='autent',
            codename='add_employee',
        )
        self.user.user_permissions.add(permission)
        response = self.client.get('/manager/')
        self.assertEqual(response.status_code, 200)

    def test_restaurant_menu_order_ticket_and_kitchen_status_workflow(self):
        self.assertEqual(self.client.get('/restaurant/').status_code, 200)
        noodles = RestaurantMenuItem.objects.create(
            name='Ginger noodles',
            category='main',
            price=Decimal('18.50'),
        )
        tea = RestaurantMenuItem.objects.create(
            name='Mint tea',
            category='drink',
            price=Decimal('4.00'),
        )
        response = self.client.post('/restaurant/', {
            'order-guest_name': 'Avery Guest',
            'order-room': self.room.pk,
            'order-notes': 'No peanuts',
            'items-TOTAL_FORMS': '3',
            'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0',
            'items-MAX_NUM_FORMS': '12',
            'items-0-menu_item': noodles.pk,
            'items-0-quantity': '2',
            'items-1-menu_item': tea.pk,
            'items-1-quantity': '1',
            'items-2-menu_item': '',
            'items-2-quantity': '',
        })
        self.assertRedirects(response, '/restaurant/')
        order = RestaurantOrder.objects.get()
        self.assertEqual(order.status, 'queued')
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.total, Decimal('41.00'))

        noodles.price = Decimal('25.00')
        noodles.save(update_fields=['price'])
        self.assertEqual(order.total, Decimal('41.00'))
        self.assertContains(self.client.get('/restaurant/'), 'Ginger noodles')

        response = self.client.post(
            f'/restaurant/orders/{order.pk}/status/',
            {'status': 'preparing'},
        )
        self.assertRedirects(response, '/restaurant/')
        order.refresh_from_db()
        self.assertEqual(order.status, 'preparing')
        self.client.post(
            f'/restaurant/orders/{order.pk}/status/',
            {'status': 'ready'},
        )
        self.client.post(
            f'/restaurant/orders/{order.pk}/status/',
            {'status': 'served'},
        )
        order.refresh_from_db()
        self.assertEqual(order.status, 'served')
        self.assertContains(self.client.get('/restaurant/'), 'Served &amp; cancelled')

    def test_restaurant_requires_an_item_and_rejects_invalid_status_moves(self):
        item = RestaurantMenuItem.objects.create(name='Soup', category='starter', price=Decimal('8.00'))
        invalid_order = self.client.post('/restaurant/', {
            'order-guest_name': 'Avery Guest',
            'order-room': '',
            'order-notes': '',
            'items-TOTAL_FORMS': '3',
            'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0',
            'items-MAX_NUM_FORMS': '12',
            'items-0-menu_item': '',
            'items-0-quantity': '',
            'items-1-menu_item': '',
            'items-1-quantity': '',
            'items-2-menu_item': '',
            'items-2-quantity': '',
        })
        self.assertEqual(invalid_order.status_code, 200)
        self.assertFalse(RestaurantOrder.objects.exists())

        order = RestaurantOrder.objects.create(guest_name='Avery Guest')
        RestaurantOrderItem.objects.create(
            order=order,
            menu_item=item,
            quantity=1,
            unit_price=item.price,
        )
        self.client.post(
            f'/restaurant/orders/{order.pk}/status/',
            {'status': 'served'},
        )
        order.refresh_from_db()
        self.assertEqual(order.status, 'queued')
        item_response = self.client.post(
            '/restaurant/',
            {'action': 'add_menu_item', 'menu-name': 'Cake', 'menu-category': 'dessert', 'menu-price': '6.25'},
        )
        self.assertRedirects(item_response, '/restaurant/')
        self.assertTrue(RestaurantMenuItem.objects.filter(name='Cake').exists())

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_management_change_sends_email_and_creates_actor_attributed_notification(self):
        manager = User.objects.create_user(
            username='hotelmanager',
            email='manager@example.com',
            password='manager-pass-123',
        )
        manager_group, _ = Group.objects.get_or_create(name='Manager')
        Employee.objects.create(name=manager, field=manager_group)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post('/guests/', {
                'first_name': 'Morgan',
                'last_name': 'Visitor',
                'phone_number': '5550199',
            })

        self.assertRedirects(response, '/guests/')
        notification = manager.hotel_notifications.get()
        self.assertEqual(notification.actor, self.user)
        self.assertIn('Morgan Visitor', notification.summary)
        self.assertEqual(notification.link, '/guests/')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('frontdesk', mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ['manager@example.com'])

        self.client.force_login(manager)
        response = self.client.get('/notifications/')
        self.assertContains(response, 'Morgan Visitor')
        self.assertContains(response, 'frontdesk')
        self.assertContains(response, '1')
        response = self.client.post(
            f'/notifications/{notification.pk}/read/',
        )
        self.assertRedirects(response, '/guests/')
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/notifications/').status_code, 403)
