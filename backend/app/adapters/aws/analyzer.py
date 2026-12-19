import os

import boto3


def load_worker():
    os.environ["OPENAI_API_KEY"] = boto3.client("ssm").get_parameter(
        Name="bizdrive-openai", WithDecryption=True
    )["Parameter"]["Value"]
    from app.worker import handler

    return handler


handler = load_worker()
