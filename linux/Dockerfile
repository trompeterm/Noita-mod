# Headless Noita training image: 32-bit Wine + Xvfb + software OpenGL (Mesa llvmpipe), and a
# Python venv with the training stack (CPU torch, Stable-Baselines3).
# GPU rendering: VirtualGL (32- and 64-bit) is included; the 32-bit NVIDIA libraries must
# match the host's driver, so they're unpacked on the cluster (linux/rosie/gpu_setup.sh).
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
        ca-certificates procps file curl \
        libegl1:i386 libopengl0:i386 libglu1-mesa:i386 libxv1:i386 \
    && curl -fsSL -o /tmp/vgl.deb https://github.com/VirtualGL/virtualgl/releases/download/3.1.5/virtualgl_3.1.5_amd64.deb \
    && curl -fsSL -o /tmp/vgl32.deb https://github.com/VirtualGL/virtualgl/releases/download/3.1.5/virtualgl32_3.1.5_amd64.deb \
    && apt-get install -y --no-install-recommends /tmp/vgl.deb /tmp/vgl32.deb \
    && rm -rf /var/lib/apt/lists/* /tmp/*.deb
RUN python3 -m venv --system-site-packages /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
    && /opt/venv/bin/pip install --no-cache-dir "gymnasium>=1.0" "stable-baselines3>=2.7,<3" \
        "pydantic>=2.14" "pydantic-settings>=2.16" python-xlib pytest lupa \
        "imageio>=2.34" "imageio-ffmpeg>=0.5" "mlflow>=2.14" "matplotlib>=3.8"
ENV PATH=/opt/venv/bin:/opt/VirtualGL/bin:$PATH \
    WINEDEBUG=-all \
    WINEDLLOVERRIDES="mscoree,mshtml=" \
    LIBGL_ALWAYS_SOFTWARE=1 \
    GALLIUM_DRIVER=llvmpipe \
    PYTHONUNBUFFERED=1
