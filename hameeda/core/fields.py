import json
import logging

from django.db import models

from . import crypto

logger = logging.getLogger(__name__)


class EncryptedTextField(models.TextField):
    description = "Text encrypted at rest with AES-256-GCM"

    def from_db_value(self, value, expression, connection):
        if value is None or value == "":
            return value
        try:
            return crypto.decrypt(value)
        except crypto.DecryptionError:
            logger.error("Could not decrypt %s.%s", self.model.__name__, self.name)
            return ""

    def to_python(self, value):
        if isinstance(value, str) and crypto.is_encrypted(value):
            try:
                return crypto.decrypt(value)
            except crypto.DecryptionError:
                return ""
        return value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None or value == "":
            return value
        return crypto.encrypt(value)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        return name, "hameeda.core.fields.EncryptedTextField", args, kwargs


class EncryptedJSONField(models.TextField):
    description = "JSON encrypted at rest"

    def from_db_value(self, value, expression, connection):
        if value in (None, ""):
            return None
        try:
            return json.loads(crypto.decrypt(value))
        except (crypto.DecryptionError, ValueError):
            return None

    def to_python(self, value):
        if value is None or isinstance(value, (dict, list)):
            return value
        try:
            return json.loads(crypto.decrypt(value))
        except (crypto.DecryptionError, ValueError, TypeError):
            return None

    def get_prep_value(self, value):
        if value is None:
            return None
        return crypto.encrypt(json.dumps(value, separators=(",", ":"), default=str))

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        return name, "hameeda.core.fields.EncryptedJSONField", args, kwargs
