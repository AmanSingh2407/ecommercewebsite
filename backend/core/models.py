import uuid
from django.db import models


# Time Stamped Model
class TimeStampedModel(models.Model):
    """
    An abstract base class model that provides self-updating
    ``created_at`` and ``updated_at`` fields.
    """
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# Abstract UUID Primary Key Base
class UUIDModel(models.Model):
    """
    An abstract base class model that provides a UUID primary key.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


# Abstract UUID + Timestamps Base
class BaseModel(UUIDModel, TimeStampedModel):
    """
    Standard base model combining UUID primary key with auto timestamps.
    """
    class Meta:
        abstract = True
