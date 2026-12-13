import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


def migrate_room_types(apps, schema_editor):
    RoomType = apps.get_model('mainapp', 'RoomType')
    Rooms = apps.get_model('mainapp', 'Rooms')
    Booking = apps.get_model('mainapp', 'Booking')
    database = schema_editor.connection.alias

    type_rates = {}
    for room_name, price in Rooms.objects.using(database).values_list('type', 'price_per_night'):
        type_rates.setdefault(room_name, []).append(price)

    type_objects = {}
    for name, rates in type_rates.items():
        room_type = RoomType.objects.using(database).create(
            name=name,
            price_per_night=max(rates),
        )
        type_objects[name] = room_type

    for room in Rooms.objects.using(database).all().iterator():
        Rooms.objects.using(database).filter(pk=room.pk).update(
            room_type_id=type_objects[room.type].pk,
        )

    for booking in Booking.objects.using(database).filter(nightly_rate=0).select_related('room').iterator():
        room = Rooms.objects.using(database).get(pk=booking.room_id)
        room_type = type_objects[room.type]
        Booking.objects.using(database).filter(pk=booking.pk).update(
            nightly_rate=room_type.price_per_night,
        )


def restore_room_types(apps, schema_editor):
    Rooms = apps.get_model('mainapp', 'Rooms')
    database = schema_editor.connection.alias
    for room in Rooms.objects.using(database).select_related('room_type').iterator():
        Rooms.objects.using(database).filter(pk=room.pk).update(
            type=room.room_type.name,
            price_per_night=room.room_type.price_per_night,
        )


class Migration(migrations.Migration):

    dependencies = [
        ('mainapp', '0009_alter_booking_nightly_rate_alter_booking_status_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='RoomType',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100, unique=True)),
                ('price_per_night', models.DecimalField(
                    decimal_places=2,
                    default=0,
                    max_digits=10,
                    validators=[django.core.validators.MinValueValidator(0)],
                )),
            ],
            options={'ordering': ['name']},
        ),
        migrations.AddField(
            model_name='rooms',
            name='room_type',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='rooms',
                to='mainapp.roomtype',
            ),
        ),
        migrations.RunPython(migrate_room_types, restore_room_types),
        migrations.RemoveField(
            model_name='rooms',
            name='type',
        ),
        migrations.RemoveField(
            model_name='rooms',
            name='price_per_night',
        ),
        migrations.RenameField(
            model_name='rooms',
            old_name='room_type',
            new_name='type',
        ),
        migrations.AlterField(
            model_name='rooms',
            name='type',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='rooms',
                to='mainapp.roomtype',
            ),
        ),
    ]
