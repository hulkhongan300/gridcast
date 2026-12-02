FROM python:3.14-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
USER nobody
EXPOSE 8000
# Hosting platforms such as Render pass the port in $PORT.
CMD ["sh", "-c", "exec uvicorn gridcast.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
