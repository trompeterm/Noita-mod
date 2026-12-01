# Headless Noita training image: 32-bit Wine + Xvfb + software OpenGL (Mesa llvmpipe), and a
# Python venv with the training stack (CPU torch, Stable-Baselines3).
# The image holds no game files and no project code: bind the Noita install, this repo and
# a scratch directory at run time (Docker -v, or Singularity --bind on Rosie), and run as a
# normal user. Build: docker build -t noita-headless linux/
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN dpkg --add-architecture i386 && apt-get update && apt-get install -y --no-install-recommends \
        wine wine32:i386 wine64 \
        libgl1:i386 libgl1-mesa-dri:i386 libglx-mesa0:i386 libgl1-mesa-dri libglx-mesa0 \
        libasound2t64:i386 libpulse0:i386 \
        xvfb xauth x11-utils x11-xserver-utils xdotool openbox \
        python3 python3-venv python3-numpy python3-pil python3-xlib \
        ca-certificates procps file \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv --system-site-packages /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
    && /opt/venv/bin/pip install --no-cache-dir "gymnasium>=1.0" "stable-baselines3>=2.7,<3" \
        "pydantic>=2.14" "pydantic-settings>=2.16" python-xlib pytest lupa
ENV PATH=/opt/venv/bin:$PATH \
    WINEDEBUG=-all \
    WINEDLLOVERRIDES="mscoree,mshtml=" \
    LIBGL_ALWAYS_SOFTWARE=1 \
    GALLIUM_DRIVER=llvmpipe \
    PYTHONUNBUFFERED=1
