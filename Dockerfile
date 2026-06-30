

# 使用 Python 3.12 slim 基础镜像
FROM python:3.12-slim

# 配置构建阶段可覆盖的 pip 镜像源，默认使用国内稳定镜像。
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

# 设置工作目录
WORKDIR /app

# 复制依赖文件
COPY requirements.txt .

# 安装 RAR 解析所需的系统工具，并安装生产依赖。
RUN sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends libarchive-tools \
    && rm -rf /var/lib/apt/lists/*
# 安装依赖：使用 BuildKit cache mount 缓存 pip 下载，避免重复拉取。
# 通过独立 BuildKit builder (kanban-builder) 构建以支持 --mount 语法。
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

# 复制应用代码
COPY . .

# 暴露主系统端口
EXPOSE 8100

# 启动主系统
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
