"""Audit the published Pillow baseline after verifying the installed upstream security patch."""

import json
import subprocess  # nosec B404 - invokes the dependency auditor
import sys
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PILLOW_SOURCE = "https://codeload.github.com/python-pillow/Pillow/tar.gz/f1d7ae17507a9131ee5f7599dd045a6ef4d40e08"
PILLOW_SHA256 = "df52016021bf423b62e56a09d5feb303d3ff429c320df4b2dbe7dff6bff25e05"
PILLOW_LINE = f"pillow @ {PILLOW_SOURCE}#sha256={PILLOW_SHA256}"


def main():
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    if requirements.splitlines().count(PILLOW_LINE) != 1:
        raise SystemExit("Update the audit when moving Pillow to a published patched release.")
    origin = json.loads(distribution("pillow").read_text("direct_url.json") or "{}")
    digest = origin.get("archive_info", {}).get("hashes", {}).get("sha256")
    if origin.get("url") != PILLOW_SOURCE or digest != PILLOW_SHA256:
        raise SystemExit("The installed Pillow build does not match the pinned upstream security fix.")

    # The released baseline remains visible to the scanner. Exempt only the issue
    # fixed by the official upstream source verified above.
    # https://github.com/advisories/GHSA-rr9w-vmjp-9cg9
    with TemporaryDirectory() as temporary:
        audit_requirements = Path(temporary) / "requirements.txt"
        audit_requirements.write_text(
            requirements.replace(PILLOW_LINE, "pillow==13.0.0"), encoding="utf-8",
        )
        subprocess.run(  # nosec B603 - fixed executable, arguments, and advisory
            [
                sys.executable, "-m", "pip_audit", "--no-deps", "--disable-pip",
                "--ignore-vuln", "CVE-2026-137940", "-r", str(audit_requirements),
            ],
            check=True,
        )


if __name__ == "__main__":
    main()
