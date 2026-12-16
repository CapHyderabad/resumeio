# Versioning & Release Checklist

Resumeio follows [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`).

## Pre-Release Verification

1. **Confirm clean tree & no personal data:**
   - Ensure no `knowledge-base/`, `applications/`, `resume-bank/`, or personal files exist in the repository.
   - Run automated privacy and test checks:
     ```bash
     pytest -q
     ```
2. **Update version & release notes:**
   - Bump `version` in `pyproject.toml` and `resumeio/__init__.py`.
   - Update `CHANGELOG.md` with release date and changes.
   - Regenerate `schemas/*.json` if any Pydantic schema changed.
3. **Build & clean-install test:**
   ```bash
   rm -rf dist build
   python3 -m build
   python3 scripts/package_skill.py --output dist/resumeio-skill.zip
   ```
   Install `dist/*.whl` into a fresh virtual environment, verify `resumeio --version`, `resumeio --help`, `resumeio init-workspace`, and run `scripts/install.sh` against a clean `$HOME`.
4. **Publish (only when explicitly authorized):**
   - Tag release (`git tag vX.Y.Z`) and push to GitHub.
   - Attach `dist/resumeio-skill.zip` to the GitHub Release.
   - Upload distribution to PyPI (`twine upload dist/*.whl dist/*.tar.gz`).
