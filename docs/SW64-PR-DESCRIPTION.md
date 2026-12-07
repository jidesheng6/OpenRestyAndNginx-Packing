# Integrate source-built SW64 toolchains into the manual nginx workflow

Keep the existing manual SW64 workflow as the single entry point, with source-built toolchain and external SDK modes. Build the SW64 SDK from pinned public sources and generate separate UOS glibc 2.34 and experimental Kylin glibc 2.28 test packages. Other platform builds remain unchanged. Publication is opt-in: source builds use isolated prereleases; external SDK builds append to latest.

Application Artifacts contain only RPM, tar.gz, ZIP and checksums. Runtime test packages, SDK, exact sources and diagnostic evidence are uploaded independently. Optional prereleases attach only the Nginx test packages and checksums. Deployment instructions stay in the repository.

Validation: UOS Actions run 47299949483 succeeded. The revised delivery separation was verified against that run's actual Artifact; package bytes were preserved. Updated workflow syntax and negative checks passed. The unified entry point and reusable workflow passed local routing and syntax checks; updated cloud execution and target hardware execution still require verification.

Current scope: Nginx 1.31.10 isolated HTTP test build, sw6b CPU configuration, no HTTPS/PCRE rewrite/gzip or OpenResty/LuaJIT support. This does not claim universal SW64 compatibility or production package readiness.
