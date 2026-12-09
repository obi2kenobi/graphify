"""Google Apps Script: one shared global scope per project, no imports.

Every .gs/.js file of an Apps Script project (the directory holding
``appsscript.json``) runs in the same global scope, so a call into another file
of the project is real without any import. Before this, .gs files were not
extracted at all and the #1659 import-evidence gate dropped every cross-file
call between the .js files of a clasp project: a real `competenzaPerBu_()`
called from three places in another file showed no callers.

The #1659 guard must still hold for ES modules and for files outside an Apps
Script project.
"""
from __future__ import annotations

from pathlib import Path

from graphify.extract import extract


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _calls(files: list[Path], base: Path) -> set[tuple[str, str, str]]:
    r = extract(files, cache_root=base / ".cache", parallel=False)
    lbl = {n["id"]: n["label"] for n in r["nodes"]}
    return {
        (lbl.get(e["source"], ""), lbl.get(e["target"], ""), e.get("confidence"))
        for e in r["edges"] if e["relation"] == "calls"
    }


def _files(base: Path) -> list[Path]:
    return sorted(p for p in base.rglob("*") if p.suffix in (".js", ".gs"))


def test_cross_file_calls_resolve_inside_an_apps_script_project(tmp_path: Path) -> None:
    _write(tmp_path / "gas/appsscript.json", '{"timeZone": "Europe/Rome"}\n')
    _write(tmp_path / "gas/Anticipato.js", "function competenzaPerBu_(a, b) {\n  return a + b;\n}\n")
    _write(tmp_path / "gas/Webapp.js", "function report() {\n  return competenzaPerBu_(1, 2);\n}\n")
    _write(tmp_path / "gas/Altro.gs", "function altro() {\n  return competenzaPerBu_(3, 4);\n}\n")
    calls = _calls(_files(tmp_path), tmp_path)
    assert ("report()", "competenzaPerBu_()", "EXTRACTED") in calls, calls
    assert ("altro()", "competenzaPerBu_()", "EXTRACTED") in calls, calls


def test_guarded_module_exports_is_still_apps_script(tmp_path: Path) -> None:
    # The usual trick to run the same file under Node tests.
    _write(tmp_path / "gas/appsscript.json", "{}\n")
    _write(tmp_path / "gas/Lib.js", "function somma_(a, b) { return a + b; }\n"
           "if (typeof module !== 'undefined' && module.exports) {\n  module.exports = { somma_: somma_ };\n}\n")
    _write(tmp_path / "gas/Uso.js", "function usa() { return somma_(1, 2); }\n")
    calls = _calls(_files(tmp_path), tmp_path)
    assert ("usa()", "somma_()", "EXTRACTED") in calls, calls


def test_project_candidate_wins_over_a_node_test_stub(tmp_path: Path) -> None:
    _write(tmp_path / "gas/appsscript.json", "{}\n")
    _write(tmp_path / "gas/Lib.js", "function somma_(a, b) { return a + b; }\n")
    _write(tmp_path / "gas/Uso.js", "function usa() { return somma_(1, 2); }\n")
    _write(tmp_path / "tools/test-somma.js", "const assert = require('assert');\n"
           "function somma_(a, b) { return 0; }\nassert.equal(somma_(1, 2), 0);\n")
    calls = _calls(_files(tmp_path), tmp_path)
    usa = {(s, t) for s, t, _ in calls if s == "usa()"}
    assert usa == {("usa()", "somma_()")}, calls
    lib = extract(_files(tmp_path), cache_root=tmp_path / ".cache2", parallel=False)
    files = {n["id"]: n.get("source_file", "") for n in lib["nodes"]}
    targets = [files.get(e["target"], "") for e in lib["edges"]
               if e["relation"] == "calls" and files.get(e["source"], "").endswith("Uso.js")]
    assert targets and all(t.endswith("gas/Lib.js") for t in targets), targets


def test_different_projects_and_es_modules_keep_the_1659_gate(tmp_path: Path) -> None:
    _write(tmp_path / "a/appsscript.json", "{}\n")
    _write(tmp_path / "a/Lib.js", "function solo_() { return 1; }\n")
    _write(tmp_path / "b/appsscript.json", "{}\n")
    _write(tmp_path / "b/Uso.js", "function usaB() { return solo_(); }\n")
    _write(tmp_path / "c/appsscript.json", "{}\n")
    _write(tmp_path / "c/Lib.js", "export function modulo_() { return 1; }\n")
    _write(tmp_path / "c/Uso.js", "function usaC() { return modulo_(); }\n")
    _write(tmp_path / "web/lib.js", "function libero() { return 1; }\n")
    _write(tmp_path / "web/uso.js", "function usaW() { return libero(); }\n")
    calls = _calls(_files(tmp_path), tmp_path)
    assert not any(s in ("usaB()", "usaC()", "usaW()") for s, _t, _c in calls), calls
