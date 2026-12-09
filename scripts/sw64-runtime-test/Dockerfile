FROM almalinux:8
RUN dnf --enablerepo=powertools install -y --setopt=install_weak_deps=False \
      ca-certificates gcc gcc-c++ file findutils gzip make perl python3 rpm tar xz \
    && dnf clean all
WORKDIR /work

