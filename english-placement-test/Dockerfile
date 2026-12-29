# Para hospedagens que usam Docker (Railway, Fly.io, VPS).
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home site && mkdir /data && chown site /data
USER site
ENV DATA_DIR=/data
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
