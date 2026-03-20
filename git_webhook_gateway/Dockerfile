# syntax=docker/dockerfile:1.7

# 使用 Python 3.12 slim 基础镜像
FROM python:3.12-slim

# 配置构建阶段可覆盖的 pip 镜像源，默认使用国内稳定镜像。
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r /tmp/requirements.txt

COPY . /srv/git_webhook_gateway

ENV PYTHONPATH=/srv
ENV GATEWAY_CONFIG_PATH=config/settings.yaml

EXPOSE 8000

CMD ["uvicorn", "git_webhook_gateway.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
