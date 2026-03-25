FROM python:3.11-slim

WORKDIR /app

ARG TEMPLATE_NAME=runpod_worker
ARG WORKER_NAME=runpod_worker

COPY runpod/templates/${TEMPLATE_NAME}/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Canonical sources from project root (de-duplicated)
COPY runpod/workers/${WORKER_NAME}.py /app/runpod_worker.py
COPY video_consumer.py /app/video_consumer.py
COPY runpod/templates/${TEMPLATE_NAME}/handler_entrypoint.py /app/handler_entrypoint.py

CMD ["python", "-u", "handler_entrypoint.py"]
