# Releasing Upholdr

Publishing requires credentials and is intentionally manual — this is the runbook
for the parts only the maintainer can do. CI never holds a PyPI token; it publishes
via **Trusted Publishing** (OIDC).

## One-time setup

1. **Name is confirmed.** `upholdr` is free on PyPI and GitHub (checked 2026-06-25).
2. **Create the GitHub repo and push:**
   ```bash
   git remote add origin git@github.com:slimbiggins007/upholdr.git
   git push -u origin main
   ```
3. **Enable private vulnerability reporting** (repo Settings → Security) and set a
   real contact in `SECURITY.md`.
4. **Configure PyPI Trusted Publishing** (no API token):
   PyPI → *Publishing* → add a GitHub Actions trusted publisher —
   - Owner `slimbiggins007`, Repository `upholdr`
   - Workflow `release.yml`, Environment `pypi`

   For the very first upload, register a **pending publisher** on PyPI (the project
   does not exist there yet) with the same details.

## Cutting a release

1. Bump `version` in `pyproject.toml` **and** `src/upholdr/__init__.py`, and update
   `CHANGELOG.md`.
2. Create a GitHub Release tagged `vX.Y.Z`. Publishing it triggers
   `.github/workflows/release.yml`, which:
   - builds the sdist + wheel (`python -m build`),
   - attaches build-provenance attestations, and
   - publishes to PyPI via Trusted Publishing (OIDC, no token).
3. Verify in a clean environment: `pip install upholdr`.

## Pre-publish checklist

- [ ] `pytest`, `ruff check .`, `mypy` all green
- [ ] `python -m build` produces `dist/*.whl` + `*.tar.gz` cleanly
- [ ] `SECURITY.md` contact is real
- [ ] `LICENSE` copyright is correct
- [ ] README renders on GitHub; quickstart commands run end-to-end
