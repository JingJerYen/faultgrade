# Copyright faultgrade contributors.
# Licensed under the Apache License, Version 2.0, see LICENSE for details.
# SPDX-License-Identifier: Apache-2.0

# The tools of the flow, in the versions it was tested with. Neither faultgrade
# nor a project is in the image; mount both into it. For x86-64 only, as the
# packages below are.
#
#   docker build -t faultgrade docker/
#   docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/work/faultgrade" faultgrade \
#       make -C example rtl gate

FROM docker.io/library/ubuntu:24.04 AS packages
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl

# Of the OSS CAD Suite (2.5 GB), Yosys with its slang frontend and the solver.
ARG OSS_CAD_SUITE=20260902
ARG OSS_CAD_SUITE_SHA256=d7d24ec3bdecfbc1a8f69c42b5190045571546f4f8293446bc08fc3139e641da
RUN date=$(echo $OSS_CAD_SUITE | sed 's/\(....\)\(..\)\(..\)/\1-\2-\3/') && \
    curl -sSfL --retry 3 -o /tmp/suite.tgz https://github.com/YosysHQ/oss-cad-suite-build/releases/download/$date/oss-cad-suite-linux-x64-$OSS_CAD_SUITE.tgz && \
    echo "$OSS_CAD_SUITE_SHA256  /tmp/suite.tgz" | sha256sum -c && \
    cd /opt && tar xzf /tmp/suite.tgz --wildcards \
        oss-cad-suite/VERSION oss-cad-suite/license oss-cad-suite/share/yosys \
        'oss-cad-suite/*/yosys' 'oss-cad-suite/*/yosys-abc' 'oss-cad-suite/*/yices-sat' \
        oss-cad-suite/bin/yosys-config \
        oss-cad-suite/lib/tcl8.6 'oss-cad-suite/lib/ld-linux-x86-64.so*' \
        'oss-cad-suite/lib/libc.so*' 'oss-cad-suite/lib/libm.so*' \
        'oss-cad-suite/lib/libstdc++.so*' 'oss-cad-suite/lib/libgcc_s.so*' \
        'oss-cad-suite/lib/libffi.so*' 'oss-cad-suite/lib/libz.so*' \
        'oss-cad-suite/lib/libtcl8.6.so*' 'oss-cad-suite/lib/libreadline.so*' \
        'oss-cad-suite/lib/libtinfo.so*' && \
    rm /tmp/suite.tgz

FROM docker.io/verilator/verilator:v5.052 AS verilator

FROM docker.io/library/ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates g++ git make perl python3 python3-venv sqlite3 && \
    rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir \
        pyslang==11.0.0 openpyxl==3.1.5
COPY --from=verilator /usr/local /usr/local
COPY --from=packages /opt/oss-cad-suite /opt/oss-cad-suite

# The mounted repositories belong to whoever mounts them.
RUN git config --system --add safe.directory '*'

# OBJCACHE: the Verilator image compiles through ccache, which is not here and
# would lose its cache with the container.
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/work/faultgrade \
    YOSYS=/opt/oss-cad-suite/bin/yosys \
    SAT_SOLVER="yices-sat -m" \
    OBJCACHE= \
    LANG=C.UTF-8 \
    HOME=/tmp
WORKDIR /work/faultgrade
CMD ["python3", "-m", "faultgrade", "tools"]
