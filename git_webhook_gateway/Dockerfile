

# 使用 Python 3.12 slim 基础镜像
FROM python:3.12-slim

# 配置构建阶段可覆盖的 pip 镜像源，默认使用国内稳定镜像。
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv

COPY requirements.txt .
# 安装依赖：使用 BuildKit cache mount 缓存 pip 下载，避免重复拉取。
# 通过独立 BuildKit builder (kanban-builder) 构建以支持 --mount 语法。
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

COPY . /srv/git_webhook_gateway

ENV PYTHONPATH=/srv
ENV GATEWAY_CONFIG_PATH=config/settings.yaml

RUN mkdir -p /srv/git_webhook_gateway/logs

EXPOSE 8000

CMD ["uvicorn", "git_webhook_gateway.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
