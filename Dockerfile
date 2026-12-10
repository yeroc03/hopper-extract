# The tool hopper-extract runs: unar and lsar (The Unarchiver), nothing else.
# process builds this as hopper-extract:1 the first time it's missing.
FROM debian:trixie-slim
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends unar \
 && rm -rf /var/lib/apt/lists/* \
 && unar -v
