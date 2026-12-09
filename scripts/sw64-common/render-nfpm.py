"""Render package architecture fields that nFPM does not expand itself."""

import argparse
from pathlib import Path

from sw64_support import DEB_ARCH, RPM_ARCH


def render(template: Path, output: Path) -> None:
    """Substitute only shared architecture identifiers, preserving nFPM variables."""
    text = template.read_text(encoding="utf-8")
    for name, value in (("SW64_RPM_ARCH", RPM_ARCH), ("SW64_DEB_ARCH", DEB_ARCH)):
        token = "${" + name + "}"
        if text.count(token) != 1:
            raise ValueError("Expected exactly one architecture token: " + token)
        text = text.replace(token, value)
    output.write_text(text, encoding="utf-8")


def main() -> None:
    """Generate a build-local configuration from the checked-in template."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    render(args.template, args.output)


if __name__ == "__main__":
    main()
