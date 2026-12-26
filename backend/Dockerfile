FROM python:3.12-slim
WORKDIR /app
# Chinese fonts for PDF reports and charts
RUN apt-get update \
  && apt-get install -y --no-install-recommends fonts-cwtex-yen fonts-droid-fallback \
  && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir .
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --start-interval=2s \
  CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
