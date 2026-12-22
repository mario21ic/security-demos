# Una sola imagen para los tres microservicios; docker-compose elige el módulo.
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV HOST=0.0.0.0 PYTHONUNBUFFERED=1
RUN useradd --system app
USER app
CMD ["python", "-m", "auth_server.app"]
