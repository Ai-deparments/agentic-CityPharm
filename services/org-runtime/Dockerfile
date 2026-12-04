# The department runtime image. Client servers pull this image; they never get the platform repository or its history.
# It contains only generic code and connector code (see .dockerignore); each client's org.json is mounted at run time.
FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml ./
COPY agentco ./agentco
COPY marketplace/connectors ./marketplace/connectors
COPY marketplace/packages ./marketplace/packages
# connector.yaml files carry internal notes; the runtime only needs the tool code
RUN find marketplace/connectors -name 'connector.yaml' -delete && pip install --no-cache-dir ".[runtime]"
ENV DATA_DIR=/data
VOLUME ["/data"]
EXPOSE 8100
CMD ["python", "-m", "agentco.runtime", "--org", "/app/org.json", "--port", "8100"]
