
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    python3-dev \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY agent-requirements.txt .

RUN pip install --no-cache-dir -r agent-requirements.txt

COPY . .

RUN python -m livekit.agents download-files

CMD ["python", "agent.py", "start"]
