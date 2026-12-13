from decimal import Decimal

from django.db import migrations


def set_example_rates(apps, schema_editor):
    RoomType = apps.get_model('mainapp', 'RoomType')
    Rooms = apps.get_model('mainapp', 'Rooms')
    Booking = apps.get_model('mainapp', 'Booking')
    database = schema_editor.connection.alias

    standard = RoomType.objects.using(database).filter(name__iexact='Standard').first()
    if standard and standard.price_per_night == Decimal('0.00'):
        standard.price_per_night = Decimal('300.00')
        standard.save(update_fields=['price_per_night'])

    chalet = RoomType.objects.using(database).filter(name__iexact='Chalet').first()
    charlet = RoomType.objects.using(database).filter(name__iexact='Charlet').first()
    if chalet is None and charlet is not None:
        charlet.name = 'Chalet'
        if charlet.price_per_night == Decimal('0.00'):
            charlet.price_per_night = Decimal('400.00')
        charlet.save(update_fields=['name', 'price_per_night'])
        chalet = charlet
    elif chalet is not None:
        if chalet.price_per_night == Decimal('0.00'):
            chalet.price_per_night = (
                charlet.price_per_night
                if charlet and charlet.price_per_night > 0
                else Decimal('400.00')
            )
            chalet.save(update_fields=['price_per_night'])
        if charlet is not None:
            Rooms.objects.using(database).filter(type_id=charlet.pk).update(type_id=chalet.pk)
            charlet.delete(using=database)

    for booking in Booking.objects.using(database).filter(nightly_rate=0).iterator():
        room = Rooms.objects.using(database).select_related('type').get(pk=booking.room_id)
        if room.type.price_per_night:
            Booking.objects.using(database).filter(pk=booking.pk).update(
                nightly_rate=room.type.price_per_night,
            )


class Migration(migrations.Migration):

    dependencies = [
        ('mainapp', '0010_roomtype_shared_rates'),
    ]

    operations = [
        migrations.RunPython(set_example_rates, migrations.RunPython.noop),
    ]
