# Integrate SW64 toolchains with the existing nginx Linux packaging

Add source-built UOS glibc 2.34 and Kylin glibc 2.28 SDK options to the existing manual SW64 workflow. Both SDK modes use `scripts/build-nginx.sh` and the mainline Linux configuration, service hooks, install paths and RPM/DEB/tar packaging templates.

Cross-build OpenSSL, PCRE2, zlib and libxcrypt statically; use target compiler probes instead of x86-generated feature headers. PCRE2 JIT and optional xslt/image_filter modules are excluded on SW64. Application downloads contain packages and checksums only; SDK/source/diagnostic artifacts remain separate. Other platform build paths are retained.

Validation: historical isolated HTTP builds for both ABI profiles passed user-reported portable and isolated RPM installation/runtime/removal tests on one UOS glibc 2.34 host. Shared full-module builds and package payload checks are being verified in Actions; new package target execution remains pending. No universal SW64 compatibility claim. Publication is opt-in; ABI profiles use separate prereleases to avoid filename collisions.
