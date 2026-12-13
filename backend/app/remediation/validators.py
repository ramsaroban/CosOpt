"""Strict allow-list validation for every value that is interpolated into a command."""
from __future__ import annotations

from app.aws_reference import EC2_ON_DEMAND, INSTANCE_ID_RE, INSTANCE_TYPE_RE, VOLUME_ID_RE, is_valid_region


class RemediationValidationError(ValueError):
    pass


def validate_region(region: str | None) -> str:
    if not region or not is_valid_region(region):
        raise RemediationValidationError(f"Region {region!r} is not a recognized AWS region.")
    return region


def validate_instance_id(resource_id: str | None) -> str:
    if not resource_id or not INSTANCE_ID_RE.fullmatch(resource_id):
        raise RemediationValidationError(f"{resource_id!r} is not a valid EC2 instance ID (i-xxxxxxxx).")
    return resource_id


def validate_volume_id(resource_id: str | None) -> str:
    if not resource_id or not VOLUME_ID_RE.fullmatch(resource_id):
        raise RemediationValidationError(f"{resource_id!r} is not a valid EBS volume ID (vol-xxxxxxxx).")
    return resource_id


def validate_instance_type(instance_type: str | None) -> str:
    if not instance_type or not INSTANCE_TYPE_RE.fullmatch(instance_type) or instance_type not in EC2_ON_DEMAND:
        raise RemediationValidationError(f"{instance_type!r} is not a supported EC2 instance type.")
    return instance_type
