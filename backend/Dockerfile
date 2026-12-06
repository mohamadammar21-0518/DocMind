FROM python:3.11-slim

# System deps for sentence-transformers + chromadb
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential gcc g++ \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# EC2 uses CPU inference. Install the CPU wheel before resolving application dependencies.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch

# Install application dependencies in a separate cached layer.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app source
COPY . .

# Cloud Run injects PORT env var — default 8080
ENV PORT=8080
EXPOSE 8080

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
