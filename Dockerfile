FROM python:3.12-slim
WORKDIR /srv/resolveai
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir pip==26.3.1 \
    && python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip check \
    && useradd --create-home resolveai
COPY app app
COPY mcp_server mcp_server
COPY data data
COPY tests tests
USER resolveai
EXPOSE 8000
CMD ["sh", "-c", "if [ -n \"$RESOLVEAI_MIGRATION_DSN\" ]; then python -m app.migrate || exit 1; unset RESOLVEAI_MIGRATION_DSN; fi; exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"]
