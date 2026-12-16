FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY app ./app

RUN pip install --no-cache-dir .

ENV SOULMATE_PORT=8091 \
    SOULMATE_RULES_PATH=/app/config/rules.yaml

EXPOSE 8091

CMD ["uvicorn", "app.web.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8091"]
