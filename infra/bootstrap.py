import secrets
from pathlib import Path

import boto3
import certifi
import psycopg
from dotenv import dotenv_values

session = boto3.Session(region_name="ap-northeast-2")
rds = session.client("rds")
cluster = rds.describe_db_clusters(DBClusterIdentifier="bizdrive")["DBClusters"][0]
host = cluster["Endpoint"]


def connect(db, user="postgres"):
    token = rds.generate_db_auth_token(DBHostname=host, Port=5432, DBUsername=user)
    return psycopg.connect(
        host=host,
        dbname=db,
        user=user,
        password=token,
        sslmode="verify-full",
        sslrootcert=certifi.where(),
        connect_timeout=30,
        autocommit=True,
    )


with connect("postgres") as c:
    if not c.execute("SELECT 1 FROM pg_database WHERE datname='bizdrive'").fetchone():
        c.execute("CREATE DATABASE bizdrive")
    if not c.execute("SELECT 1 FROM pg_roles WHERE rolname='bizdrive_app'").fetchone():
        c.execute("CREATE ROLE bizdrive_app LOGIN")
    c.execute("GRANT rds_iam TO bizdrive_app")

with connect("bizdrive") as c, c.transaction():
    if not c.execute("SELECT to_regclass('public.employee')").fetchone()[0]:
        c.execute(Path("db/schema.sql").read_text())
    else:
        migrations_dir = Path("db/migrations")
        if migrations_dir.is_dir():
            for mig in sorted(migrations_dir.glob("*.sql")):
                c.execute(mig.read_text())
    c.execute("""
        REVOKE ALL ON DATABASE bizdrive FROM PUBLIC;
        GRANT CONNECT ON DATABASE bizdrive TO bizdrive_app;
        REVOKE CREATE ON SCHEMA public FROM PUBLIC;
        GRANT USAGE ON SCHEMA public TO bizdrive_app;
        GRANT SELECT ON ALL TABLES IN SCHEMA public TO bizdrive_app;
        GRANT INSERT, UPDATE ON employee, project, vehicle, reservation, trip, odometer_photo,
          expense, refuel, analysis_job, validation_issue, maintenance_item,
          daily_usage TO bizdrive_app;
        GRANT INSERT ON audit_log, analysis_attempt, maintenance_record TO bizdrive_app;
        GRANT INSERT, UPDATE ON app_setting TO bizdrive_app;
        REVOKE DELETE ON refuel FROM bizdrive_app;
        REVOKE INSERT, UPDATE ON corporate_card FROM bizdrive_app;
        REVOKE UPDATE ON maintenance_record FROM bizdrive_app;
        GRANT DELETE ON validation_issue, vehicle TO bizdrive_app;
    """)
with connect("bizdrive", "bizdrive_app") as c:
    c.execute("SELECT 1 FROM app_setting")
ssm = session.client("ssm")
env = dotenv_values("../.env")
key = env.get("OPENAI_API_KEY")
if not key:
    raise SystemExit("OpenAI 키가 없습니다")
ssm.put_parameter(Name="bizdrive-openai", Value=key, Type="SecureString", Overwrite=True)
erp_key = env.get("ERP_API_KEY")
if env.get("ERP_API_URL") and not erp_key:
    raise SystemExit("ERP API 키가 없습니다")
if erp_key:
    ssm.put_parameter(Name="bizdrive-erp", Value=erp_key, Type="SecureString", Overwrite=True)
try:
    ssm.put_parameter(Name="bizdrive-jwt", Value=secrets.token_urlsafe(48), Type="SecureString")
except ssm.exceptions.ParameterAlreadyExists:
    pass
print(host, cluster["DbClusterResourceId"])
