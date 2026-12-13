"""Static AWS reference data used for validation and fallback estimates.

Everything here is versioned with the code, so analysis results are reproducible
and no AWS API is ever called.
"""
from __future__ import annotations

import re

PRICING_REFERENCE = "AWS public On-Demand list prices, us-east-1, Linux, captured for CosOpt v1.0"
HOURS_PER_MONTH = 730.0  # AWS convention: 24 * 365 / 12

KNOWN_REGIONS: frozenset[str] = frozenset(
    {
        "us-east-1", "us-east-2", "us-west-1", "us-west-2",
        "af-south-1",
        "ap-east-1", "ap-south-1", "ap-south-2", "ap-southeast-1", "ap-southeast-2",
        "ap-southeast-3", "ap-southeast-4", "ap-southeast-5", "ap-southeast-7",
        "ap-northeast-1", "ap-northeast-2", "ap-northeast-3",
        "ca-central-1", "ca-west-1",
        "eu-central-1", "eu-central-2", "eu-west-1", "eu-west-2", "eu-west-3",
        "eu-north-1", "eu-south-1", "eu-south-2",
        "il-central-1", "me-south-1", "me-central-1", "mx-central-1",
        "sa-east-1",
        "us-gov-east-1", "us-gov-west-1",
    }
)

# Billing exports sometimes contain a location name instead of a region code.
LOCATION_TO_REGION: dict[str, str] = {
    "us east (n. virginia)": "us-east-1",
    "us east (ohio)": "us-east-2",
    "us west (n. california)": "us-west-1",
    "us west (oregon)": "us-west-2",
    "asia pacific (mumbai)": "ap-south-1",
    "asia pacific (singapore)": "ap-southeast-1",
    "asia pacific (sydney)": "ap-southeast-2",
    "asia pacific (tokyo)": "ap-northeast-1",
    "asia pacific (seoul)": "ap-northeast-2",
    "canada (central)": "ca-central-1",
    "eu (frankfurt)": "eu-central-1",
    "europe (frankfurt)": "eu-central-1",
    "eu (ireland)": "eu-west-1",
    "europe (ireland)": "eu-west-1",
    "eu (london)": "eu-west-2",
    "europe (london)": "eu-west-2",
    "eu (paris)": "eu-west-3",
    "europe (paris)": "eu-west-3",
    "eu (stockholm)": "eu-north-1",
    "europe (stockholm)": "eu-north-1",
    "south america (sao paulo)": "sa-east-1",
}

GLOBAL_REGION_VALUES = frozenset({"", "global", "aws-global", "none", "n/a", "na"})

INSTANCE_ID_RE = re.compile(r"^i-(?:[0-9a-f]{8}|[0-9a-f]{17})$")
VOLUME_ID_RE = re.compile(r"^vol-(?:[0-9a-f]{8}|[0-9a-f]{17})$")
INSTANCE_TYPE_RE = re.compile(r"^[a-z][a-z0-9-]*\.[a-z0-9]+$")
AVAILABILITY_ZONE_RE = re.compile(r"^([a-z]{2}(?:-gov)?-[a-z]+-\d)[a-z]$")
ACCOUNT_ID_RE = re.compile(r"^\d{12}$")

RESOURCE_TYPE_EC2 = "ec2_instance"
RESOURCE_TYPE_EBS = "ebs_volume"

ID_PREFIX_TO_TYPE = {"i-": RESOURCE_TYPE_EC2, "vol-": RESOURCE_TYPE_EBS}
ID_PATTERN_BY_TYPE = {RESOURCE_TYPE_EC2: INSTANCE_ID_RE, RESOURCE_TYPE_EBS: VOLUME_ID_RE}

# instance type -> (hourly USD, vCPU, memory GiB)
EC2_ON_DEMAND: dict[str, tuple[float, int, float]] = {
    "t3.nano": (0.0052, 2, 0.5), "t3.micro": (0.0104, 2, 1), "t3.small": (0.0208, 2, 2),
    "t3.medium": (0.0416, 2, 4), "t3.large": (0.0832, 2, 8), "t3.xlarge": (0.1664, 4, 16),
    "t3.2xlarge": (0.3328, 8, 32),
    "m5.large": (0.096, 2, 8), "m5.xlarge": (0.192, 4, 16), "m5.2xlarge": (0.384, 8, 32),
    "m5.4xlarge": (0.768, 16, 64), "m5.8xlarge": (1.536, 32, 128),
    "m6i.large": (0.096, 2, 8), "m6i.xlarge": (0.192, 4, 16), "m6i.2xlarge": (0.384, 8, 32),
    "m6i.4xlarge": (0.768, 16, 64),
    "c5.large": (0.085, 2, 4), "c5.xlarge": (0.17, 4, 8), "c5.2xlarge": (0.34, 8, 16),
    "c5.4xlarge": (0.68, 16, 32),
    "r5.large": (0.126, 2, 16), "r5.xlarge": (0.252, 4, 32), "r5.2xlarge": (0.504, 8, 64),
    "r5.4xlarge": (1.008, 16, 128),
}

# EBS volume type -> USD per GB-month (storage only; excludes provisioned IOPS/throughput)
EBS_GB_MONTH: dict[str, float] = {
    "gp2": 0.10, "gp3": 0.08, "io1": 0.125, "io2": 0.125, "st1": 0.045, "sc1": 0.015, "standard": 0.05,
}

SIZE_LADDER = ["nano", "micro", "small", "medium", "large", "xlarge", "2xlarge", "4xlarge", "8xlarge"]

SERVICE_ALIASES: dict[str, str] = {
    "amazonec2": "Amazon EC2",
    "amazon elastic compute cloud": "Amazon EC2",
    "amazon elastic compute cloud - compute": "Amazon EC2",
    "ec2": "Amazon EC2",
    "ec2 - other": "EC2 - Other",
    "amazons3": "Amazon S3",
    "amazon simple storage service": "Amazon S3",
    "s3": "Amazon S3",
    "amazonrds": "Amazon RDS",
    "amazon relational database service": "Amazon RDS",
    "rds": "Amazon RDS",
    "awslambda": "AWS Lambda",
    "aws lambda": "AWS Lambda",
    "amazoncloudwatch": "Amazon CloudWatch",
    "amazon cloudwatch": "Amazon CloudWatch",
    "awsdatatransfer": "AWS Data Transfer",
    "aws data transfer": "AWS Data Transfer",
    "amazonvpc": "Amazon VPC",
    "amazon virtual private cloud": "Amazon VPC",
    "amazondynamodb": "Amazon DynamoDB",
    "amazon dynamodb": "Amazon DynamoDB",
    "awselb": "Elastic Load Balancing",
    "elastic load balancing": "Elastic Load Balancing",
}


def canonical_service(value: str) -> str:
    return SERVICE_ALIASES.get(value.strip().lower(), value.strip())


def is_valid_region(region: str | None) -> bool:
    return bool(region) and region in KNOWN_REGIONS


def infer_type_from_id(resource_id: str) -> str | None:
    for prefix, rtype in ID_PREFIX_TO_TYPE.items():
        if resource_id.startswith(prefix):
            return rtype
    return None


def downsize_target(instance_type: str) -> str | None:
    """One size smaller in the same family, only if it is in the reference price table."""
    if "." not in instance_type:
        return None
    family, size = instance_type.split(".", 1)
    if size not in SIZE_LADDER:
        return None
    idx = SIZE_LADDER.index(size)
    for smaller in reversed(SIZE_LADDER[:idx]):
        candidate = f"{family}.{smaller}"
        if candidate in EC2_ON_DEMAND:
            return candidate
    return None
