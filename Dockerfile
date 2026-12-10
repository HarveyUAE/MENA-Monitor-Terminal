FROM python:3.12-slim
WORKDIR /app
RUN mkdir /data && chown 65532:65532 /data
COPY scripts/fetch_feeds.py scripts/event_monitor.py scripts/situation_service.py scripts/
COPY scripts/gazetteer.json scripts/
COPY data/situation*.json data/
ENV PYTHONUNBUFFERED=1 MENA_SITUATION_STATE=/data
CMD ["python", "scripts/situation_service.py"]
