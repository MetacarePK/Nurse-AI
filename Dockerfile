FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MODELS_DIR=/models
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Mia's voice (Kokoro) and hearing (Whisper), downloaded once when the image is built: about 1 GB.
# Spanish has its own hearing model; its voice is recorded ahead (app/static/mia/es). "base" is faster and
# lighter than "small" but mishears more.
ARG WHISPER_MODEL=base.en
ARG WHISPER_ES_MODEL=small
RUN mkdir -p /models \
    && python -c "import urllib.request as u; base='https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/'; [u.urlretrieve(base + f, '/models/' + f) for f in ('kokoro-v1.0.onnx', 'voices-v1.0.bin')]" \
    && python -c "from faster_whisper import download_model; download_model('${WHISPER_MODEL}', output_dir='/models/whisper')" \
    && python -c "from faster_whisper import download_model; download_model('${WHISPER_ES_MODEL}', output_dir='/models/whisper-es')" \
    && chmod -R a+rX /models

COPY main.py .
COPY app ./app

# Run as an ordinary user that can write only the data and report folders.
RUN useradd --system --uid 10001 nurse \
    && mkdir -p data reports \
    && chown nurse:nurse data reports
USER nurse

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)"

# One worker only: visits in progress are held in this process's memory.
# The port is not published; requests arrive through the server's Caddy, so its forwarded headers are trusted.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
