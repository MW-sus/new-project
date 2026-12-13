
from django.urls import include, path
from django.contrib import admin
from . import views as webapp_views
from django.contrib.auth import views as auth_views
from autent import views as autent_views
from .views import CreateEmployee



urlpatterns = [
    path('admin/', admin.site.urls),
    path('reception/', webapp_views.index2, name='reception'),
    path('ceo/', webapp_views.ceo, name='ceo'),
    path('manager/', webapp_views.manager, name='manager'),
    path('manager/new-employee', CreateEmployee.as_view(), name='new_employee'),
    path('manager/manage_staff/', webapp_views.manage_staff, name='manage_staff'),
    path('restaurant/', webapp_views.restaurant, name='restaurant'),
    path('restaurant/menu/<int:item_id>/toggle/', webapp_views.toggle_restaurant_menu_item, name='toggle_restaurant_menu_item'),
    path('restaurant/orders/<int:order_id>/status/', webapp_views.update_restaurant_order_status, name='update_restaurant_order_status'),
    path('guests/', webapp_views.manage_guest, name='manage_guest'),
    path('bookings/', webapp_views.bookings, name='bookings'),
    path('bookings/<int:booking_id>/check-in/', webapp_views.check_in_booking, name='check_in_booking'),
    path('bookings/<int:booking_id>/check-out/', webapp_views.check_out_booking, name='check_out_booking'),
    path('bookings/<int:booking_id>/extend/', webapp_views.extend_booking, name='extend_booking'),
    path('bookings/<int:booking_id>/receipt/', webapp_views.receipt, name='receipt'),
    path('rooms/<int:room_id>/', webapp_views.room_detail, name='room_detail'),
    path('room-types/', webapp_views.room_types, name='room_types'),
    path('accounting/', webapp_views.accounting, name='accounting'),
    path('notifications/', webapp_views.notifications, name='notifications'),
    path('notifications/<int:notification_id>/read/', webapp_views.mark_notification_read, name='mark_notification_read'),
    path('', webapp_views.dashboard, name='dashboard'),
    path('signup/', autent_views.signup, name='signup'),
    path('login/', auth_views.LoginView.as_view(template_name='autent/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(template_name='autent/logout.html'), name='logout'),
    path("api/grid/", webapp_views.grid_data, name="grid_data"),
]
