FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -r -u 10001 gyuki && mkdir /app/data && chown gyuki /app/data
COPY glinfra glinfra
COPY bot bot
COPY config config
USER gyuki
ENV GYUKI_DB=/app/data/gyuki.sqlite3 PYTHONUNBUFFERED=1
VOLUME /app/data
CMD ["python", "-m", "bot"]
