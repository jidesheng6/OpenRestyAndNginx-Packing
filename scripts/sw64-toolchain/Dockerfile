FROM almalinux:8
# AlmaLinux 8 keeps texinfo and some build dependencies in PowerTools.
RUN dnf --enablerepo=powertools install -y --setopt=install_weak_deps=False \
      gcc gcc-c++ make bison flex texinfo gmp-devel mpfr-devel libmpc-devel \
      zlib-devel git patch diffutils perl python3 rpm cpio xz gzip tar file findutils \
    && dnf clean all
WORKDIR /work
CMD ["bash"]
