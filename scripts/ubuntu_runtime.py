"""Security baseline for the Ubuntu 22.04 reference package."""

import subprocess


# USN-9793-1, CVE-2026-95619. Compare Debian revisions, not version strings.
MIN_LIBSTDCXX = "12.3.0-1ubuntu1~22.04.5"


def check_libstdcxx(version):
    if (not isinstance(version, str) or not version or not version[0].isdigit()
            or subprocess.run(["dpkg", "--validate-version", version]).returncode
            or subprocess.run(["dpkg", "--compare-versions", version, "ge", MIN_LIBSTDCXX]).returncode):
        raise ValueError(f"Ubuntu 22.04 requires libstdc++6 >= {MIN_LIBSTDCXX} (USN-9793-1), got {version!r}")
