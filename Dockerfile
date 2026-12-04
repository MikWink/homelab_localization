FROM python:3.13-slim
WORKDIR /app
COPY app.py floorplan.py floorplan.js esp_monitor.py esp_monitor.js calibration.py calibration.js proximity.py proximity.js room.py room.js signal.js /app/
RUN mkdir -p /data && chown 65534:65534 /data
USER 65534:65534
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=10s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).read()" || exit 1
CMD ["python", "-u", "app.py"]
