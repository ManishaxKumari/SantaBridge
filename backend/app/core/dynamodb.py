"""DynamoDB resource construction shared by repository adapters."""

import boto3
from boto3.resources.base import ServiceResource

from app.core.config import Settings


def create_dynamodb_resource(settings: Settings) -> ServiceResource:
    """Create a DynamoDB resource using the normal AWS credential chain.

    Local development supplies ``DYNAMODB_ENDPOINT_URL``. AWS deployments omit
    it and use the execution role's credentials; this module never embeds keys.
    """
    return boto3.resource(
        "dynamodb",
        region_name=settings.aws_region,
        endpoint_url=settings.dynamodb_endpoint_url,
    )
