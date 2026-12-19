import os

import boto3
from mangum import Mangum


def load_api():
    ssm = boto3.client("ssm")
    os.environ["JWT_SECRET"] = ssm.get_parameter(Name="bizdrive-jwt", WithDecryption=True)[
        "Parameter"
    ]["Value"]
    if os.environ.get("ERP_API_URL"):
        os.environ["ERP_API_KEY"] = ssm.get_parameter(Name="bizdrive-erp", WithDecryption=True)[
            "Parameter"
        ]["Value"]
    from app.main import app

    return Mangum(app, lifespan="off")


handler = load_api()
