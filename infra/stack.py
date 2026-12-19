"""CloudFormation JSON 생성. worker가 준비되기 전에는 큐에 이벤트를 보관한다."""

import json
import os
import sys

host, cluster, api, analyzer, pages = sys.argv[1:]
erp_api_url = os.environ["ERP_API_URL"]
resources = {}
origins = [pages, "http://localhost:5173", "http://localhost:4173"]


def add(name, kind, **props):
    resources[name] = {"Type": "AWS::" + kind, "Properties": props}
    return {"Ref": name}


def sub(value):
    return {"Fn::Sub": value}


def arn(name):
    return {"Fn::GetAtt": [name, "Arn"]}


def policy(*statements):
    return {"Version": "2012-10-17", "Statement": statements}


def allow(actions, target, **options):
    return dict(Effect="Allow", Action=actions, Resource=target, **options)


bucket_name = sub("bizdrive-${AWS::AccountId}-${AWS::Region}")
bucket_arn = "arn:aws:s3:::bizdrive-${AWS::AccountId}-${AWS::Region}"
dlq = add(
    "Dlq",
    "SQS::Queue",
    QueueName="bizdrive-dlq",
    VisibilityTimeout=360,
    MessageRetentionPeriod=1209600,
    SqsManagedSseEnabled=True,
)
queue = add(
    "Analyze",
    "SQS::Queue",
    QueueName="bizdrive-analyze",
    VisibilityTimeout=360,
    SqsManagedSseEnabled=True,
    RedrivePolicy={"deadLetterTargetArn": arn("Dlq"), "maxReceiveCount": 2},
)
add(
    "NotificationPolicy",
    "SQS::QueuePolicy",
    Queues=[queue],
    PolicyDocument=policy(
        allow(
            "sqs:SendMessage",
            arn("Analyze"),
            Principal={"Service": "s3.amazonaws.com"},
            Condition={
                "ArnEquals": {"aws:SourceArn": sub(bucket_arn)},
                "StringEquals": {"aws:SourceAccount": {"Ref": "AWS::AccountId"}},
            },
        )
    ),
)
prefixes = ["originals/", "receipts/"]
bucket = add(
    "Bucket",
    "S3::Bucket",
    BucketName=bucket_name,
    PublicAccessBlockConfiguration={
        "BlockPublicAcls": True,
        "IgnorePublicAcls": True,
        "BlockPublicPolicy": True,
        "RestrictPublicBuckets": True,
    },
    CorsConfiguration={
        "CorsRules": [
            {
                "AllowedOrigins": origins,
                "AllowedMethods": ["PUT", "GET", "HEAD"],
                "AllowedHeaders": [
                    "Content-Type",
                    "If-None-Match",
                    "x-amz-checksum-sha256",
                    "Content-Length",
                ],
                "MaxAge": 3600,
            }
        ]
    },
    NotificationConfiguration={
        "QueueConfigurations": [
            {
                "Event": "s3:ObjectCreated:*",
                "Queue": arn("Analyze"),
                "Filter": {"S3Key": {"Rules": [{"Name": "prefix", "Value": p}]}},
            }
            for p in prefixes
        ]
    },
)
resources["Bucket"].update(
    DependsOn="NotificationPolicy", DeletionPolicy="Retain", UpdateReplacePolicy="Retain"
)


def function(label, image, memory, timeout, secrets, extra, env_extra=None):
    name = "bizdrive-" + label.lower()
    group = label + "Log"
    add(group, "Logs::LogGroup", LogGroupName="/aws/lambda/" + name, RetentionInDays=7)
    role = label + "Role"
    secret_arns = [
        sub("arn:aws:ssm:${AWS::Region}:${AWS::AccountId}:parameter/bizdrive-" + s) for s in secrets
    ]
    add(
        role,
        "IAM::Role",
        RoleName=name,
        AssumeRolePolicyDocument=policy(
            {"Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"Service": "lambda.amazonaws.com"}}
        ),
        Policies=[
            {
                "PolicyName": "bizdrive-runtime",
                "PolicyDocument": policy(
                    allow(["logs:CreateLogStream", "logs:PutLogEvents"], arn(group)),
                    allow(
                        "rds-db:connect",
                        sub(
                            "arn:aws:rds-db:${AWS::Region}:${AWS::AccountId}:dbuser:"
                            + cluster
                            + "/bizdrive_app"
                        ),
                    ),
                    allow("ssm:GetParameter", secret_arns if len(secret_arns) > 1 else secret_arns[0]),
                    allow(
                        "s3:GetObject",
                        [
                            sub(bucket_arn + "/" + p + "*")
                            for p in prefixes + (["templates/"] if label == "Api" else [])
                        ],
                    ),
                    *extra,
                ),
            }
        ],
    )
    variables = {
        "DB_AUTH": "iam",
        "DB_HOST": host,
        "DB_USER": "bizdrive_app",
        "DB_NAME": "bizdrive",
        "DB_CA_BUNDLE": "/etc/ssl/certs/ca-certificates.crt",
        "ADAPTERS": "aws",
        "BUCKET": bucket,
        "QUEUE_URL": queue,
        "CORS_ORIGINS": ",".join(origins),
        **(env_extra or {}),
    }
    return add(
        label,
        "Lambda::Function",
        FunctionName=name,
        PackageType="Image",
        Architectures=["arm64"],
        Code={"ImageUri": image},
        Role=arn(role),
        MemorySize=memory,
        Timeout=timeout,
        Environment={"Variables": variables},
    )


api_fn = function(
    "Api",
    api,
    1024,
    29,
    ["jwt", "erp"],
    [
        allow("s3:ListBucket", sub(bucket_arn)),
        allow("s3:PutObject", [sub(bucket_arn + "/" + p + "*") for p in prefixes]),
        allow("sqs:SendMessage", arn("Analyze")),
    ],
    {"ERP_API_URL": erp_api_url},
)
if analyzer:
    worker = function(
        "Analyzer",
        analyzer,
        3008,
        60,
        ["openai"],
        [
            allow(
                ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"],
                [arn("Analyze"), arn("Dlq")],
            )
        ],
    )
    for source, limit in [("Analyze", 3), ("Dlq", 2)]:
        add(
            source + "Mapping",
            "Lambda::EventSourceMapping",
            FunctionName=worker,
            BatchSize=1,
            EventSourceArn=arn(source),
            ScalingConfig={"MaximumConcurrency": limit},
        )
    add(
        "Warmup",
        "Events::Rule",
        Name="bizdrive-analyzer-warmup",
        ScheduleExpression="rate(5 minutes)",
        Targets=[{"Id": "analyzer", "Arn": arn("Analyzer"), "Input": json.dumps({"warmup": True})}],
    )
    add(
        "WarmupInvoke",
        "Lambda::Permission",
        FunctionName=worker,
        Action="lambda:InvokeFunction",
        Principal="events.amazonaws.com",
        SourceArn=arn("Warmup"),
    )

http = add("Http", "ApiGatewayV2::Api", Name="bizdrive-http", ProtocolType="HTTP")
add(
    "Integration",
    "ApiGatewayV2::Integration",
    ApiId=http,
    IntegrationType="AWS_PROXY",
    IntegrationUri=arn("Api"),
    PayloadFormatVersion="2.0",
    TimeoutInMillis=29500,
)
add(
    "Route", "ApiGatewayV2::Route", ApiId=http, RouteKey="$default", Target=sub("integrations/${Integration}")
)
add(
    "Stage",
    "ApiGatewayV2::Stage",
    ApiId=http,
    StageName="$default",
    AutoDeploy=True,
    DefaultRouteSettings={"ThrottlingBurstLimit": 100, "ThrottlingRateLimit": 50},
)
add(
    "Invoke",
    "Lambda::Permission",
    FunctionName=api_fn,
    Action="lambda:InvokeFunction",
    Principal="apigateway.amazonaws.com",
    SourceArn=sub("arn:aws:execute-api:${AWS::Region}:${AWS::AccountId}:${Http}/*"),
)
print(
    json.dumps(
        {
            "Resources": resources,
            "Outputs": {
                "Endpoint": {"Value": {"Fn::GetAtt": ["Http", "ApiEndpoint"]}},
                "BucketName": {"Value": bucket},
            },
        }
    )
)
