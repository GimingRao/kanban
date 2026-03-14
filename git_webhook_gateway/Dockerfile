FROM python:3.12-slim

WORKDIR /srv

RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY . /srv/git_webhook_gateway

ENV PYTHONPATH=/srv
ENV GATEWAY_CONFIG_PATH=config/settings.yaml

EXPOSE 8000

CMD ["uvicorn", "git_webhook_gateway.app.main:app", "--host", "0.0.0.0", "--port", "8000"]