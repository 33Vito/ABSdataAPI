# Agent instructions

- Read [README.md](README.md) before you create, move or rename any file. It sets the repository layout, the naming rules (lowercase kebab-case) and the evidence rules.
- Treat [docs/research/abs-api-research.md](docs/research/abs-api-research.md) as the source of truth for ABS API behaviour. Present only verified claims as facts.
- After you move or rename a file, update every relative link that points to it and check that each one resolves, including `#section` anchors.
- Never commit generated output (`outputs/`) or secrets.
- When you create, merge, rename or delete a branch, or finish a milestone on one, update [docs/branch-map.html](docs/branch-map.html). Add or change the branch's entry in `BRANCHES` in [scripts/build_branch_map.py](scripts/build_branch_map.py) (parent, purpose, done, next), run `git fetch --all --prune` so every branch is known locally or on `origin`, then run `python3 scripts/build_branch_map.py`. The script skips, with a warning, a branch it cannot find, and stops if `main` or the branch it reads code from (`CONTENT_REF`) is missing. Commit the script and the page together on `main`. Never edit the HTML by hand.
