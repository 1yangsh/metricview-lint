# Changelog

## 0.2.0 (2026-12-07)

- Lint dbt-databricks models with `materialized='metric_view'` (Jinja is masked, line numbers are kept). The MCP `lint_metric_view` tool accepts them too.
- Inline suppression: `# metricview-lint: disable=MV302`, `disable-next-line=...` and `disable-file=...`.
- `[tool.metricview-lint]` in `pyproject.toml` (`disable`, `warnings-as-errors`, `all-yaml`), and `--no-config`.
- `--format sarif` for GitHub code scanning.
- New rule MV802 (warning): a parameter that is declared but never used.
- MV801 now flags a parameter default that references another parameter.
- MV505 explains that a sign can't be written before a parameter in `offset` (`-back`); it belongs in the parameter's value.
- MV702 flags `cluster_by` with both `cols` and `auto`.

## 0.1.1 (2026-11-22)

- JSON Schema for editor autocompletion (`schemas/databricks-metric-view.json`, `--print-schema`), submitted to SchemaStore for `*.metric_view.yaml`.
- MCP Registry metadata (`server.json`).

## 0.1.0 (2026-11-22)

- First release: 43 rules covering structure, names, expressions, joins, window measures, `format` metadata, materialization and parameters.
- `.sql` support for `CREATE VIEW ... WITH METRICS` and `ALTER VIEW ... AS $$`.
- Output formats: `text`, `json`, `github` (PR annotations).
- MCP server (`--mcp`) for Claude Code and other MCP clients.
- pre-commit hook and GitHub Action.
