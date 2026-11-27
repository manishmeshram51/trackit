from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    email = models.EmailField(unique=True)

    # Optional: keep username required by AbstractUser, or allow login via email
    REQUIRED_FIELDS = ["email"]

    def __str__(self) -> str:
        return self.email