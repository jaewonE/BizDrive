FROM python:3.12-slim AS base
WORKDIR /var/task
COPY pyproject.toml .
RUN python -c "import tomllib; print(*tomllib.load(open('pyproject.toml','rb'))['project']['dependencies'],sep='\n')" > /tmp/base && pip install --no-cache-dir -r /tmp/base mangum awslambdaric
ENTRYPOINT ["python","-m","awslambdaric"]
FROM base AS api
COPY app app
CMD ["app.lambda_api.handler"]
FROM base AS analyzer
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
RUN python -c "import tomllib; print(*tomllib.load(open('pyproject.toml','rb'))['project']['optional-dependencies']['analysis'],sep='\n')" > /tmp/analysis && pip install --no-cache-dir -r /tmp/analysis && python -c 'import rapidocr, onnxruntime'
ENV HOME=/tmp
COPY app app
CMD ["app.adapters.aws.analyzer.handler"]
