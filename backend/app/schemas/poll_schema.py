"""Validation schemas for poll creation and responses."""

from marshmallow import Schema, fields, validate, validates, ValidationError


class OptionInputSchema(Schema):
    """A single poll option."""

    label = fields.String(
        required=True,
        validate=validate.Length(min=1, max=200, error="Option label must be 1-200 characters"),
    )


class CreatePollSchema(Schema):
    """Validates poll creation input."""

    title = fields.String(
        required=True,
        validate=validate.Length(min=1, max=500, error="Title must be 1-500 characters"),
    )
    description = fields.String(
        load_default=None,
        validate=validate.Length(max=2000, error="Description must be under 2000 characters"),
    )
    options = fields.List(
        fields.Nested(OptionInputSchema),
        required=True,
        validate=validate.Length(
            min=2, max=20, error="Poll must have between 2 and 20 options",
        ),
    )
    closes_at = fields.DateTime(load_default=None, format="iso")

    @validates("title")
    def validate_title(self, value):
        if not value.strip():
            raise ValidationError("Title cannot be blank")

    @validates("options")
    def validate_unique_options(self, value):
        labels = [opt["label"].strip().lower() for opt in value]
        if len(labels) != len(set(labels)):
            raise ValidationError("Option labels must be unique")
