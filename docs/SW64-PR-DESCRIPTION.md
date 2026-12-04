# Add experimental SW64 toolchain and isolated nginx CI

The existing SW64 workflow requires an externally supplied SDK. This adds a separate manual workflow that builds GCC 12.3.0/binutils 2.41 from pinned public SW64 sources and packages an isolated HTTP-only Nginx and runtime test.

The workflow supports separate UOS glibc 2.34 and experimental Kylin glibc 2.28 profiles, both using the current sw6b CPU configuration. It checks SDK relocation, ELF architecture/loader, target dependencies, RPM installation scope and RPM/tar/ZIP payloads and permissions. Artifacts are uploaded only after checks pass; optional releases use separate prerelease tags. Existing platform builds and the latest release workflow are unchanged.

## Validation

- Passed local workflow/Bash/Python static checks and source checksum verification.
- Passed nFPM packaging regression and archive checks using fixtures.
- Read actual UOS/Kylin ELF files; documented loader/SONAME and symbol-version differences.
- GitHub build: **not run yet — replace with the actual run URL and result**.
- Target hardware execution: **not run yet — record OS, CPU, glibc and full results**.

## Current limits

- Experimental test packages only; CPU compatibility beyond the tested configuration is not claimed.
- Nginx is pinned to 1.31.10, without HTTPS, PCRE rewrite or gzip.
- OpenResty/LuaJIT SW64 integration is not included.
- Kylin 2.28 and UOS 2.34 are separate ABI targets; no universal SW64 binary compatibility claim.

