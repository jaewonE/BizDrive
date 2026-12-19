import json

import boto3

from app.config import Settings


class SqsQueue:
    def __init__(self, settings: Settings):
        self.client = boto3.client("sqs", region_name=settings.aws_region)
        self.url = settings.queue_url

    def send(self, job_id: str) -> None:
        self.client.send_message(QueueUrl=self.url, MessageBody=json.dumps({"job_id": job_id}))
