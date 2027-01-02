# The Linux that programs.sh builds in
FROM ubuntu:24.04
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends clang lld binutils glslang-tools libvulkan-dev libc6-dev && rm -rf /var/lib/apt/lists/*
