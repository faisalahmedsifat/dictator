FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    xdotool \
    xclip \
    libportaudio2 \
    portaudio19-dev \
    libpulse0 \
    pulseaudio-utils \
    libxcb-cursor0 \
    libxcb-xinerama0 \
    libxkbcommon-x11-0 \
    libegl1 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src/ src/

RUN pip install --no-cache-dir . \
    && pip install --no-cache-dir --no-deps openwakeword \
    && dictator models download moonshine-small

ENTRYPOINT ["dictator", "run"]
CMD []
