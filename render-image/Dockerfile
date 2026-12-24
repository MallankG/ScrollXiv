# The room where scene code runs: Python, manim, LaTeX and fonts. Works on Intel and Apple Silicon.
#
#   docker build -t scrollxiv-render render-image
#
# Our own code is not in here. It is mounted read-only at run time, so changing a template needs no
# rebuild. All the locks (no network, read-only, no privileges) are set in render/sandbox.py.
ARG BASE=ubuntu:24.04

FROM ${BASE} AS build
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3.12-venv python3.12-dev gcc g++ pkg-config libcairo2-dev libpango1.0-dev
COPY requirements.txt /tmp/requirements.txt
RUN python3.12 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

FROM ${BASE}
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3.12 libcairo2 libpango-1.0-0 libpangocairo-1.0-0 libpangoft2-1.0-0 \
      texlive-latex-base texlive-latex-extra texlive-fonts-recommended dvisvgm \
      fonts-inter fonts-noto-core fonts-noto-cjk \
 && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/* \
 && fc-cache -f \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin scene
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH LANG=C.UTF-8 PYTHONUNBUFFERED=1
USER 10001:10001
WORKDIR /tmp
