# Image for re-running the jan_24 experiments on Cloud Run with the fixed
# preprocessing binaries.  Build from the FactorGraph repo root:
#
#   docker build -f experiments/jan_24/202612/Dockerfile -t jan24-rerun:<tag> .
#
# Layout matches what jan_24/run_experiment.py expects:
#   /workspace/FactorGraph   (this repo, copied from the build context)
#   /workspace/kissat        (appu226/kissat, branch cav_2024)
#   /workspace/bfss/bin      (readCnf from BooleanFunctionalSynthesis/bfss)
#   /workspace/cudd-3.0.0

FROM ubuntu:22.04

ARG CUDD_COMMIT=20857e7b5f0e4c806888a807032a3c6eee849ac1
# kissat_dump_cnf fixes (0840ad4) + tests (4d6d32d)
ARG KISSAT_COMMIT=4d6d32dec30d808973d562d5079fe0f3b2d53b63
ARG BFSS_COMMIT=fc3561b

ENV DEBIAN_FRONTEND=noninteractive
ENV LD_LIBRARY_PATH=/workspace/kissat/build:/workspace/cudd-3.0.0/cudd/.libs:/workspace/FactorGraph/build/out/blif_solve_lib:/workspace/FactorGraph/build/out/factor_graph:/workspace/FactorGraph/build/out/dd:/workspace/FactorGraph/build/out/jan_24:/workspace/FactorGraph/build/out/oct_22:/workspace/FactorGraph/build/out/mustool

RUN apt-get update \
    && apt-get install --no-install-recommends -y \
        automake \
        build-essential \
        ca-certificates \
        cmake \
        git \
        libboost-dev \
        libtool \
        libz-dev \
        python3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

RUN git clone https://github.com/appu226/cudd.git cudd-3.0.0 \
    && git -C cudd-3.0.0 checkout "$CUDD_COMMIT" \
    && cd cudd-3.0.0 \
    && ./configure ACLOCAL=aclocal AUTOMAKE=automake --enable-shared --disable-static --enable-dddmp \
    && make -j4

RUN git clone https://github.com/appu226/kissat.git kissat \
    && git -C kissat checkout "$KISSAT_COMMIT" \
    && cd kissat \
    && ./configure -fPIC \
    && make -j4 -C build libkissat.a libkissat.so

RUN git clone https://github.com/BooleanFunctionalSynthesis/bfss.git bfss \
    && git -C bfss checkout "$BFSS_COMMIT" \
    && mkdir -p bfss/bin \
    && g++ -O3 -std=c++11 -o bfss/bin/readCnf bfss/src/readCnf.cpp

COPY . /workspace/FactorGraph
WORKDIR /workspace/FactorGraph

RUN cmake -S . -B build/out -DCMAKE_BUILD_TYPE=Release \
    && cmake --build build/out --parallel 4 \
        --target oct_22 innermost_existential remove_unaries kissat_preprocess check_progress

ARG IMAGE_TAG=unset
ENV IMAGE_TAG=$IMAGE_TAG

ENTRYPOINT ["python3", "jan_24/run_experiment_cloud.py"]
CMD ["--help"]
