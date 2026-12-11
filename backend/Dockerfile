# Imagem do backend para desenvolvimento local (docker compose).
# No Render o deploy continua sendo o nativo de Python (sem Docker).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    POETRY_VIRTUALENVS_CREATE=false \
    POETRY_NO_INTERACTION=1

# bibliotecas para compilar o mysqlclient + certificados (TLS do TiDB)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       pkg-config default-libmysqlclient-dev build-essential ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN pip install --no-cache-dir "poetry>=2,<3"
COPY pyproject.toml poetry.lock ./
RUN poetry install --no-root

COPY . .

EXPOSE 8000
ENTRYPOINT ["sh", "/app/docker/entrypoint.sh"]
