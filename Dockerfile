FROM python:3.12-slim
WORKDIR /app
COPY . .
# This image is intended for CLI scans, not a public-facing HTTP deployment.
ENTRYPOINT ["python", "app.py"]
CMD ["--help"]
