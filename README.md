# code-graph-analysis

Static code analysis tool that builds call graphs and assesses the impact/blast radius of code changes. Powered by [tree-sitter](https://tree-sitter.github.io/tree-sitter/) for multi-language parsing and [NetworkX](https://networkx.org/) for graph operations.

## Supported Languages

Python, TypeScript, JavaScript, Java, Go, Rust, C, C++, C#, Ruby, PHP, Kotlin, Swift

## Installation

```bash
pip install .
```

For interactive graph visualization, install the optional `viz` extra:

```bash
pip install ".[viz]"
```

## Usage

### Analyze a codebase

Parse a repository and build its call graph:

```bash
code-graph-analysis analyze /path/to/repo
```

The graph is saved to `.code-graph-analysis/graph.pkl` inside the target repo by default. Use `-o` to specify a custom output path.

### Impact analysis

Show the blast radius of a symbol — what breaks if you change it:

```bash
code-graph-analysis impact MyClass.my_method
```

Options:
- `-d upstream|downstream` — direction of traversal (default: `upstream`)
- `--depth N` — max traversal depth (default: `3`)

### Symbol context

Get a 360-degree view of a symbol — callers, callees, and relationships:

```bash
code-graph-analysis context MyClass.my_method
```

### Visualize

Open an interactive graph visualization in the browser:

```bash
code-graph-analysis visualize
```

Options:
- `--no-files` — hide File nodes to reduce clutter
- `--no-defines` — hide DEFINES edges
- `--no-open` — save HTML without opening the browser
- `-o path.html` — custom output path

Requires the `viz` extra (`pip install ".[viz]"`).

### Stats

Print graph statistics:

```bash
code-graph-analysis stats
```

## Development

```bash
pip install ".[dev]"
pytest
```

## License

See [LICENSE](LICENSE) for details.
