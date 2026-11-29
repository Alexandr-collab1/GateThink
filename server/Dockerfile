# Build from the project folder:  docker build -f server/Dockerfile -t tollgate-server .
FROM python:3.12-slim
WORKDIR /app
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt
# The server only needs the parts of the app package that call Claude (no Qt).
COPY tollgate/__init__.py tollgate/config.py tollgate/llm.py tollgate/
COPY server/ server/
ENV TOLLGATE_SERVER_DB=/data/codes.db
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000"]
