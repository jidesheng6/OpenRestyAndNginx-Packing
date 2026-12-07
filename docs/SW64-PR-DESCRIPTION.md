# Add experimental SW64 toolchain and isolated nginx CI

Build the SW64 SDK from pinned public sources and generate separate UOS glibc 2.34 and experimental Kylin glibc 2.28 test packages. The existing platform builds and latest release workflow remain unchanged.

Application Artifacts contain only RPM, tar.gz, ZIP and checksums. Runtime test packages, SDK, exact sources and diagnostic evidence are uploaded independently. Optional prereleases attach only the Nginx test packages and checksums. Deployment instructions stay in the repository.

Validation: UOS Actions run 47299949483 succeeded. The revised delivery separation was verified against that run's actual Artifact; package bytes were preserved. Updated workflow syntax and negative checks passed. The revised cloud workflow and target hardware execution still require verification.

Current scope: Nginx 1.31.10 isolated HTTP test build, sw6b CPU configuration, no HTTPS/PCRE rewrite/gzip or OpenResty/LuaJIT support. This does not claim universal SW64 compatibility or production package readiness.
