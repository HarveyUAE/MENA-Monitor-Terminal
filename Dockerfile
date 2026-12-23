FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MENA_SITUATION_STATE=/data
RUN mkdir /data && chown 65532:65532 /data
COPY scripts/atomic_io.py scripts/safe_http.py scripts/fetch_feeds.py scripts/maritime_incidents.py scripts/event_monitor.py scripts/situation_service.py scripts/
COPY scripts/gazetteer.json scripts/
COPY data/situation*.json data/
USER 65532:65532
HEALTHCHECK --interval=60s --timeout=5s --retries=3 CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:%s/health'%os.environ.get('PORT','8080'),timeout=4)"
CMD ["python", "scripts/situation_service.py"]
