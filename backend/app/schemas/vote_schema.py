"""Validation schema for vote submission."""

from marshmallow import Schema, fields


class VoteSchema(Schema):
    """Validates vote input."""

    option_id = fields.String(
        required=True,
        error_messages={"required": "option_id is required"},
    )
