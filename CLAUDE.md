# Project Instructions

## Git Commits

- Commit messages must be a single line (no multi-line bodies).
- Never include `Co-Authored-By` trailers.

## Improver State

- No backward compatibility for old pickled states. If the schema changes, users must re-run `improve init`.
- Do not add `__getattr__` fallbacks or migration code for old pickles.
