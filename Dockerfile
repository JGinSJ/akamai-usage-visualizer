FROM python:3.11-alpine

WORKDIR /app

# Install runtime dependencies for psycopg2
RUN apk add --no-cache libpq

COPY requirements.txt .

# Install build dependencies, build Python packages, then remove build deps to keep image lean
RUN apk add --no-cache --virtual .build-deps \
    gcc \
    python3-dev \
    musl-dev \
    postgresql-dev \
    && pip install --no-cache-dir -r requirements.txt \
    && apk del .build-deps

COPY . .

CMD ["python", "main.py"]
