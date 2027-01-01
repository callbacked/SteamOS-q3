# The Linux that runs bundle.sh and disk.sh on a Mac. setup.py builds this image and starts it by itself.
FROM ubuntu:24.04
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends squashfs-tools btrfs-progs e2fsprogs python3 && rm -rf /var/lib/apt/lists/*
