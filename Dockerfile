# 使用 Python 3.12 slim 基础镜像
FROM python:3.12-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖，gcc 用于编译 psycopg2
RUN apt-get update && apt-get install -y gcc && rm -rf /var/lib/apt/lists/*

# 复制依赖文件
COPY requirements.txt .

# 安装 Python 依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY . .

# 暴露主系统端口
EXPOSE 8100

# 启动主系统
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]