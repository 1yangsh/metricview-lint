from __future__ import annotations

import json

from metricview_lint.cli import main

SQL = """\
-- comment line
CREATE OR REPLACE VIEW main.shop.kpis
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
source: main.shop.orders
measures:
  - name: revenue
    expr: amount
$$;
"""


def test_sql_file_lines_map_to_the_file(tmp_path, capsys):
    f = tmp_path / "kpis.sql"
    f.write_text(SQL)
    assert main([str(f)]) == 1
    out = capsys.readouterr().out
    assert f"{f}:10: error MV302" in out


def test_directory_and_json(tmp_path, capsys):
    (tmp_path / "ok.yaml").write_text(
        "version: 1.1\nsource: t\nmeasures:\n  - {name: n, expr: COUNT(1)}\n"
    )
    (tmp_path / "ignored.txt").write_text("not yaml: [")
    assert main([str(tmp_path), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_warnings_as_errors(tmp_path):
    f = tmp_path / "w.yaml"
    f.write_text("version: 1.1\nsource: t\nmeasures:\n  - expr: COUNT(1)\n")
    assert main([str(f)]) == 0
    assert main([str(f), "--warnings-as-errors"]) == 1


def test_github_format(tmp_path, capsys):
    f = tmp_path / "e.yaml"
    f.write_text("version: 1.1\nsource: t\nmeasures:\n  - {name: n, expr: x}\n")
    main([str(f), "--format", "github"])
    assert capsys.readouterr().out.startswith(f"::error file={f},line=4,title=MV302::")


def test_list_rules(capsys):
    assert main(["--list-rules"]) == 0
    assert "MV302" in capsys.readouterr().out


def test_unrelated_yaml_is_skipped(tmp_path, capsys):
    (tmp_path / "ci.yml").write_text("on: push\njobs:\n  build: {runs-on: ubuntu-latest}\n")
    assert main([str(tmp_path)]) == 0
    assert main([str(tmp_path), "--all-yaml"]) == 1


BAD_MEASURE = "version: 1.1\nsource: t\nmeasures:\n  - name: m\n    expr: amount{comment}\n"


def test_inline_disable_on_the_line(tmp_path, capsys):
    f = tmp_path / "a.yaml"
    f.write_text(BAD_MEASURE.format(comment="  # metricview-lint: disable=MV302"))
    assert main([str(f), "--no-config"]) == 0


def test_inline_disable_on_its_own_line_covers_the_next(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text(
        "version: 1.1\nsource: t\nmeasures:\n  - name: m\n"
        "    # metricview-lint: disable-next-line=MV302\n    expr: amount\n"
    )
    assert main([str(f), "--no-config"]) == 0


def test_inline_disable_other_code_does_not_silence(tmp_path, capsys):
    f = tmp_path / "a.yaml"
    f.write_text(BAD_MEASURE.format(comment="  # metricview-lint: disable=MV106"))
    assert main([str(f), "--no-config"]) == 1
    assert "MV302" in capsys.readouterr().out


def test_disable_file_without_codes(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("# metricview-lint: disable-file\n" + BAD_MEASURE.format(comment=""))
    assert main([str(f), "--no-config"]) == 0


def test_inline_disable_inside_sql_maps_to_file_lines(tmp_path):
    f = tmp_path / "kpis.sql"
    f.write_text(SQL.replace("expr: amount", "expr: amount  # metricview-lint: disable=MV302"))
    assert main([str(f), "--no-config"]) == 0


def test_pyproject_config(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.metricview-lint]\ndisable = ["MV302"]\nwarnings-as-errors = true\n'
    )
    f = tmp_path / "a.yaml"
    f.write_text(BAD_MEASURE.format(comment=""))
    monkeypatch.chdir(tmp_path)
    assert main([str(f)]) == 0
    assert main([str(f), "--no-config"]) == 1


def test_sarif_output(tmp_path, capsys):
    f = tmp_path / "a.yaml"
    f.write_text(BAD_MEASURE.format(comment=""))
    assert main([str(f), "--format", "sarif", "--no-config"]) == 1
    sarif = json.loads(capsys.readouterr().out)
    run = sarif["runs"][0]
    assert sarif["version"] == "2.1.0"
    assert [r["id"] for r in run["tool"]["driver"]["rules"]] == ["MV302"]
    res = run["results"][0]
    assert res["ruleId"] == "MV302" and res["level"] == "error"
    assert res["locations"][0]["physicalLocation"]["region"]["startLine"] == 5


DBT_MODEL = """\
{{ config(
    materialized='metric_view',
    databricks_tags={'team': 'finance'},
) }}

{# order metrics #}
version: 0.1
source: {{ ref('orders') }}
dimensions:
  - name: order_date
    expr: order_date
measures:
  - name: revenue
    expr: amount
"""


def test_dbt_metric_view_model(tmp_path, capsys):
    f = tmp_path / "orders_mv.sql"
    f.write_text(DBT_MODEL)
    assert main([str(f), "--no-config"]) == 1
    out = capsys.readouterr().out
    assert f"{f}:14: error MV302" in out
    assert "MV000" not in out


def test_dbt_model_backtick_source_and_semicolon(tmp_path):
    f = tmp_path / "orders_mv.sql"
    f.write_text(
        '{{ config(materialized="metric_view") }}\n'
        "version: 1.1\nsource: `main`.`shop`.`orders`\n"
        "measures:\n  - name: n\n    expr: COUNT(1)\n;\n"
    )
    assert main([str(f), "--no-config"]) == 0


def test_other_dbt_models_are_ignored(tmp_path):
    f = tmp_path / "stg.sql"
    f.write_text("{{ config(materialized='view') }}\nselect * from {{ ref('raw') }}\n")
    assert main([str(f), "--no-config"]) == 0
