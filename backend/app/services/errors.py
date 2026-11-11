"""Errors raised by services and turned into JSON responses in app/main.py."""


class ServiceError(Exception):
    """A request that can't be done, with a message safe to show the user."""

    status_code = 400

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code


class NotFound(ServiceError):
    status_code = 404


class Conflict(ServiceError):
    """Duplicate value, or a record that is still in use."""
    status_code = 409
