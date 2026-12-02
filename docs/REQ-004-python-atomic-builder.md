---
status: completed
---

# REQ-004: Python-Only Atomic Site Builder

We folded temporary staging, deterministic cleanup, and repository-root path
defaults into `publish_site` and `_parse_args` in
[build_site.py](../scripts/build_site.py), and deleted `build.sh` along with the
`shellcheck` and `shfmt` tooling dependencies. This supersedes
[REQ-001](REQ-001-initial-site.md) item 1's shell entrypoint and the shell
linter steps in item 10.

## Considered Options

- **Minimal `SitePublisher` or rich `StagingWorkspace` `Protocol`s:** Rejected
  per boundary discipline (*one adapter = hypothetical*) because there is a
  single filesystem publishing target tested locally via `tmp_path`.
- **Thin `build.sh` wrapper:** Rejected because keeping a second language
  solely to call `uv run` retained `shellcheck` and `shfmt` tax with zero
  remaining logic.

## Consequences

- `publish_site` stages output into a sibling `tempfile.TemporaryDirectory`
  (`.public-stage.*`), swaps any existing `output_dir` via a backup path, and
  restores the backup automatically if renaming fails.
- Both local development and GitHub Actions no longer require `shellcheck` or
  `shfmt`, and staging/cleanup invariants are covered directly by `pytest`.
- `publish_site` and `main` report per-textbook processing progress and a final
  build summary to stdout while keeping validation and path errors on stderr.
