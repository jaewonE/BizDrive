import os

import boto3
from mangum import Mangum


def load_api():
    os.environ["JWT_SECRET"] = boto3.client("ssm").get_parameter(Name="bizdrive-jwt", WithDecryption=True)[
        "Parameter"
    ]["Value"]
    from app.main import app

    return Mangum(app, lifespan="off")


handler = load_api()
