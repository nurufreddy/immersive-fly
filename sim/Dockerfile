# syntax=docker/dockerfile:1

# ArduPilot SITL (software in the loop): ArduPlane with the quadplane frame.
# Builds natively on arm64 (Apple Silicon) and amd64. See sim/README.md.

ARG UBUNTU_VERSION=24.04

# Build stage: compile the arduplane SITL binary.
FROM ubuntu:${UBUNTU_VERSION} AS build

# Pinned stable ArduPlane release. The build stops if the tag ever points at a different commit.
ARG ARDUPILOT_TAG=Plane-4.7.3
ARG ARDUPILOT_COMMIT=d9c5097c3d8333435712ffed86bca8ce00c4bb46
# Parallel compile jobs. 4 fits in the memory Docker Desktop gives by default.
ARG JOBS=4
ARG DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        git \
        python3 \
        python3-venv \
    && rm -rf /var/lib/apt/lists/*

# Python packages the ArduPilot build uses: code generators for MAVLink and DroneCAN,
# and pexpect, which the SITL build scripts import.
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir \
        empy==3.3.4 \
        lxml==6.2.0 \
        dronecan==1.0.27 \
        pexpect==4.9.0
ENV PATH=/opt/venv/bin:$PATH

# Shallow clone of the release and all of its git submodules, like the
# `git clone --recursive` in ArduPilot's BUILD.md.
RUN git clone --depth 1 --branch "${ARDUPILOT_TAG}" https://github.com/ArduPilot/ardupilot.git /ardupilot \
    && actual="$(git -C /ardupilot rev-parse HEAD)" \
    && if [ "$actual" != "${ARDUPILOT_COMMIT}" ]; then \
        echo "Tag ${ARDUPILOT_TAG} is commit $actual, expected ${ARDUPILOT_COMMIT}" >&2; exit 1; \
    fi \
    && git -C /ardupilot submodule update --init --recursive --depth 1 --jobs 4

WORKDIR /ardupilot
# The submodules are already at the commits the release pins, so waf must not
# update them. That also keeps the compile step offline.
RUN ./waf configure --board sitl --no-submodule-update \
    && ./waf plane -j "${JOBS}"

# Runtime stage: only the binary, its default parameters, and a small init process.
FROM ubuntu:${UBUNTU_VERSION}

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /usr/sbin/nologin sitl

COPY --from=build /ardupilot/build/sitl/bin/arduplane /usr/local/bin/arduplane
COPY --from=build /ardupilot/Tools/autotest/default_params/quadplane.parm /opt/sitl/quadplane.parm
COPY immersive-fly.parm /opt/sitl/immersive-fly.parm
COPY --chmod=0755 entrypoint.sh /usr/local/bin/sitl-entrypoint

USER sitl
WORKDIR /home/sitl
EXPOSE 5760 5762 5763

# tini forwards stop signals, so `docker compose down` stops the simulator right away.
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/sitl-entrypoint"]
