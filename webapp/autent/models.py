from django.db import models
from django.contrib.auth.models import User, Group

class Employee(models.Model):
    name = models.OneToOneField(User, on_delete=models.CASCADE)
    field = models.ForeignKey(Group, on_delete=models.SET_NULL, null=True)

    def __str__(self):
        return f"{self.name}"
