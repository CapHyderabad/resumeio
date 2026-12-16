"""Package the canonical Resumeio Agent Skill into a standalone ZIP archive."""

from __future__ import annotations

import argparse
from pathlib import Path
import zipfile


def package_skill(repo_root: Path, output_zip: Path) -> Path:
    """Create a clean, portable zip containing resumeio/SKILL.md and references/."""
    skill_dir = repo_root / ".agents" / "skills" / "resumeio"
    if not (skill_dir / "SKILL.md").exists():
        raise FileNotFoundError(f"Canonical skill not found at {skill_dir}")

    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(skill_dir.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.name == ".DS_Store":
                continue
            arcname = Path("resumeio") / file_path.relative_to(skill_dir)
            zf.write(file_path, arcname.as_posix())
    return output_zip


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone Resumeio Agent Skill ZIP.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("dist/resumeio-skill.zip"),
        help="Output ZIP path (default: dist/resumeio-skill.zip)",
    )
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parents[1]
    out = package_skill(repo_root, args.output)
    print(f"Created skill archive: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
