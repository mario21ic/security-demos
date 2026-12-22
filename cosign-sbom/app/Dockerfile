FROM python:3.13-alpine

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .

# Se cambia con --build-arg para simular una imagen distinta con el mismo tag.
ARG APP_VERSION=1.0.0
ENV APP_VERSION=${APP_VERSION}

USER nobody
EXPOSE 8080
CMD ["python", "app.py"]
