"""Officina fork: the terse lookups an agent uses must work where ripgrep is not
installed (git grep fallback) and must find tests that load code without
importing it (Node `vm` harnesses, Apps Script projects)."""
from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

from graphify import terse
from graphify.paths import _is_test_path
from graphify.terse import dispatch_terse

SRC = "function computeStock_(d) {\n  return 1;\n}\nfunction report() {\n  return computeStock_(2);\n}\n"
TEST = ("const vm = require('vm');\nconst ctx = {};\n"
        "vm.runInContext(require('fs').readFileSync('gas/A.js', 'utf8'), ctx);\n"
        "if (ctx.computeStock_('2026-01-01') !== 1) process.exit(1);\n"
        "console.log(ctx.computeStock_(3));\n")


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "gas").mkdir()
    (tmp_path / "tools").mkdir()
    (tmp_path / "gas" / "A.js").write_text(SRC)
    (tmp_path / "tools" / "test-stock.js").write_text(TEST)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    nodes = [
        {"id": "a_compute", "label": "computeStock_()", "source_file": "gas/A.js", "source_location": "L1"},
        {"id": "a_report", "label": "report()", "source_file": "gas/A.js", "source_location": "L4"},
    ]
    links = [{"source": "a_report", "target": "a_compute", "relation": "calls", "source_file": "gas/A.js",
              "source_location": "L5"}]
    out = tmp_path / "indice"
    out.mkdir()
    (out / "graph.json").write_text(json.dumps({"nodes": nodes, "links": links}))
    (out / ".graphify_root").write_text(str(tmp_path))
    return out / "graph.json"


def _run(args):
    o, e = io.StringIO(), io.StringIO()
    rc = dispatch_terse(args[0], args[1:], o, e)
    return rc, o.getvalue() + e.getvalue()


def test_kebab_case_test_scripts_are_tests():
    assert _is_test_path("tools/test-anticipato.js")
    assert _is_test_path("scripts/test-deploy.sh")
    assert not _is_test_path("src/testing.js")


def test_callers_cross_check_falls_back_to_git_grep(tmp_path, monkeypatch):
    gp = _repo(tmp_path)
    monkeypatch.setattr(terse.shutil, "which", lambda n: None if n == "rg" else "/usr/bin/" + n)
    rc, out = _run(["callers", "computeStock_", "--graph", str(gp)])
    assert rc == 0
    assert "gas/A.js:5  report()" in out
    assert "tools/test-stock.js:4" in out          # the vm-loaded call, a graph miss
    assert "skipped" not in out


def test_tests_finds_vm_loaded_harness_by_text(tmp_path, monkeypatch):
    gp = _repo(tmp_path)
    monkeypatch.setattr(terse.shutil, "which", lambda n: None if n == "rg" else "/usr/bin/" + n)
    rc, out = _run(["tests", "computeStock_", "--graph", str(gp)])
    assert rc == 0
    assert "tools/test-stock.js:4  (text, 2 call lines)" in out


def test_tests_ignores_a_stub_of_the_function_inside_a_test(tmp_path, monkeypatch):
    gp = _repo(tmp_path)
    g = json.loads(gp.read_text())
    g["nodes"].append({"id": "t_stub", "label": "computeStock_()", "source_file": "tools/test-other.js",
                       "source_location": "L2"})
    gp.write_text(json.dumps(g))
    monkeypatch.setattr(terse.shutil, "which", lambda n: None if n == "rg" else "/usr/bin/" + n)
    rc, out = _run(["tests", "gas/A.js:computeStock_", "--graph", str(gp)])
    assert rc == 0
    assert "tools/test-stock.js:4  (text, 2 call lines)" in out
