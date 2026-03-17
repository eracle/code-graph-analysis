# Roadmap: Agent Integration & Distribution

## Goal

Make code-graph-analysis usable by AI agents (via MCP) and maximize discovery by publishing across multiple channels.

## Phase 1 — MCP Server

Add an `mcp` subcommand that speaks the Model Context Protocol over stdio, wrapping the existing CLI/library.

### Tools to expose

| Tool | Maps to | Description |
|------|---------|-------------|
| `analyze` | `cli analyze` | Index a repository, persist graph to `.code-graph/` |
| `impact` | `cli impact` | Blast radius for a symbol (upstream/downstream BFS) |
| `context` | `cli context` | 360-degree view: callers, callees, relationships |
| `search` | new | Search symbols by name or pattern |
| `stats` | `cli stats` | Graph statistics (node/edge counts by kind) |

### Design decisions

- Use the Python `mcp` SDK (`pip install mcp`).
- Thin adapter layer: each tool delegates to existing library functions, returns structured JSON.
- Tool results should include **next-step hints** (e.g., "Next: use `context` to inspect callers") to guide agent workflow.
- Add `mcp` as an optional dependency group: `pip install code-graph-analysis[mcp]`.

### Deliverables

- `src/code_graph_analysis/mcp_server.py` — MCP server implementation.
- New CLI subcommand: `code-graph-analysis mcp` (starts stdio server).
- Entry point in `pyproject.toml`.

## Phase 2 — CLAUDE.md Template

Ship a ready-to-use CLAUDE.md snippet that users can drop into their repo. This teaches the agent *when* to call each tool.

### Content

- "MUST run impact before editing any symbol."
- "MUST run detect_changes before committing."
- "MUST warn the user if impact returns HIGH or CRITICAL risk."
- Tools quick-reference table.
- Risk level definitions (d=1/d=2/d=3).

### Deliverables

- `templates/CLAUDE.md` — template file.
- `code-graph-analysis init` CLI command that scaffolds `.mcp.json` + `CLAUDE.md` into the current project.

## Phase 3 — npm Wrapper

Publish a thin npm package so users can run via `npx`:

```
npx code-graph-analysis mcp
```

### Approach

The npm package is a shim that calls `uvx code-graph-analysis mcp` (requires `uv` installed) or falls back to `code-graph-analysis mcp` if already on PATH.

### Deliverables

- `npm/` directory with `package.json` + `bin/cli.js`.
- Publish to npm as `code-graph-analysis`.

## Phase 4 — Distribution & Listings

Publish and list across channels for maximum exposure.

### Package registries

| Channel | Format | Priority |
|---------|--------|----------|
| PyPI | Python package | Already available |
| npm | JS shim (Phase 3) | High |
| Homebrew | Formula or tap | Medium |
| conda-forge | Conda package | Medium |
| Docker Hub | Container image | Low |

### MCP directories

| Directory | Priority |
|-----------|----------|
| mcp.so | High |
| awesome-mcp-servers (GitHub) | High |
| Smithery.ai | Medium |
| Glama.ai | Medium |

### General visibility

- GitHub: topics (`code-analysis`, `call-graph`, `tree-sitter`, `mcp`, `static-analysis`), good README with badges.
- Show HN / r/programming / r/ClaudeAI posts at launch.

## Phase 5 — Claude Code Skills (optional)

If deeper Claude Code integration is desired, ship workflow-specific skill files.

### Skills

| Skill | Workflow |
|-------|----------|
| `exploring` | "How does X work?" — query + context |
| `impact-analysis` | "What breaks if I change X?" — impact + context |
| `debugging` | "Why is X failing?" — query + context + trace |
| `refactoring` | Rename / extract / split safely |

### Deliverables

- `templates/skills/` directory with skill markdown files.
- `code-graph-analysis init --skills` scaffolds them into `.claude/skills/`.

## Execution Order

```
Phase 1 (MCP server)        — core value, everything depends on this
  |
  +-- Phase 2 (CLAUDE.md)   — immediate follow-up, small effort
  |
  +-- Phase 3 (npm wrapper) — parallel with Phase 2
        |
        +-- Phase 4 (listings) — once installable via npx/uvx
              |
              +-- Phase 5 (skills) — polish, optional
```
