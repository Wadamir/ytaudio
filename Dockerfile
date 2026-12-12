FROM node:24-bookworm-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /app

# Install required system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    python3 \
    python3-venv \
    ffmpeg \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Create and configure python virtual environment
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install application dependencies along with SOCKS5 proxy support extension
COPY bot/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt && \
    pip install --no-cache-dir "python-telegram-bot[socks]==21.6"

# Copy application source code
COPY bot /app/bot

ENV PYTHONPATH=/app

RUN groupadd --gid 10001 ytaudio && useradd --uid 10001 --gid ytaudio --create-home ytaudio \
    && mkdir -p /storage/audio /storage/db /storage/auth \
    && chown -R ytaudio:ytaudio /app /storage /home/ytaudio

USER ytaudio

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os; os.kill(1, 0)"

# Execute the main module of the application
CMD ["python", "-m", "bot.main"]
