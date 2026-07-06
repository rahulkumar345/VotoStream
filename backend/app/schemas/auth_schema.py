"""Validation schemas for authentication requests."""

from marshmallow import Schema, fields, validate, validates, ValidationError


class RegisterSchema(Schema):
    """Validates user registration input."""

    email = fields.Email(required=True, error_messages={"required": "Email is required"})
    password = fields.String(
        required=True,
        validate=validate.Length(min=8, max=128, error="Password must be 8-128 characters"),
    )
    display_name = fields.String(
        required=True,
        validate=validate.Length(min=1, max=100, error="Display name must be 1-100 characters"),
    )

    @validates("display_name")
    def validate_display_name(self, value):
        if not value.strip():
            raise ValidationError("Display name cannot be blank")


class LoginSchema(Schema):
    """Validates login input."""

    email = fields.Email(required=True, error_messages={"required": "Email is required"})
    password = fields.String(required=True, error_messages={"required": "Password is required"})
