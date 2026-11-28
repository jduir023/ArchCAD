"""Packaging allow-lists must ship every runtime module reachable from main.py.

Walks the import graph (including importlib.import_module) and compares it
to $AppFiles in packaging/build_msi.ps1 and $appFiles in
packaging/build_msix.ps1. This test is expected to FAIL on master before
the allow-list fix and PASS after it.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = (
    ROOT / 'packaging' / 'build_msi.ps1',
    ROOT / 'packaging' / 'build_msix.ps1',
)
ENTRY = 'main'


def _local_modules() -> set[str]:
    return {p.stem for p in ROOT.glob('*.py')}


def allow_list(script: Path) -> set[str]:
    text = script.read_text(encoding='utf-8')
    match = re.search(r'\$[Aa]ppFiles\s*=\s*@\((.*?)\)', text, re.S)
    assert match, f'no $AppFiles / $appFiles array in {script}'
    return set(re.findall(r'"([^"]+)"', match.group(1)))


def _str_const(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _str_list(node):
    if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return None
    out = []
    for elt in node.elts:
        value = _str_const(elt)
        if value is None:
            return None
        out.append(value)
    return out


def _name(node):
    return node.id if isinstance(node, ast.Name) else None


def local_imports(path: Path, local: set[str]) -> set[str]:
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    found = set()
    constants: dict[str, list[str]] = {}
    loop_vars: dict[str, list[str]] = {}

    def bind(target, values):
        if values is None:
            return
        name = _name(target)
        if name:
            constants[name] = list(values)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            values = _str_list(node.value)
            if values is None:
                one = _str_const(node.value)
                values = [one] if one is not None else None
            for t in node.targets:
                bind(t, values)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            values = _str_list(node.value)
            if values is None:
                one = _str_const(node.value)
                values = [one] if one is not None else None
            bind(node.target, values)
        elif isinstance(node, ast.For):
            values = _str_list(node.iter)
            if values is None:
                src = _name(node.iter)
                values = constants.get(src) if src else None
            name = _name(node.target)
            if name and values:
                loop_vars[name] = list(values)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split('.')[0])
        elif isinstance(node, ast.Call):
            func = node.func
            is_dyn = (
                (isinstance(func, ast.Name) and func.id == '__import__')
                or (isinstance(func, ast.Attribute) and func.attr == 'import_module')
            )
            if not is_dyn or not node.args:
                continue
            arg = node.args[0]
            value = _str_const(arg)
            if value:
                found.add(value.split('.')[0])
                continue
            name = _name(arg)
            if not name:
                continue
            for item in loop_vars.get(name, constants.get(name, [])):
                found.add(item.split('.')[0])
    return {name for name in found if name in local}


def runtime_py_modules() -> set[str]:
    local = _local_modules()
    seen: set[str] = set()
    queue = [ENTRY]
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        path = ROOT / f'{name}.py'
        if not path.is_file():
            continue
        for dep in local_imports(path, local):
            if dep not in seen:
                queue.append(dep)
    return {f'{name}.py' for name in seen}


def test_packaging_allow_lists_include_runtime_modules():
    needed = runtime_py_modules()
    assert 'main.py' in needed
    missing = {}
    for script in SCRIPTS:
        have = allow_list(script)
        missed = sorted(needed - have)
        if missed:
            missing[script.name] = missed
    assert not missing, (
        'packaging allow-lists omit runtime modules reachable from main.py: '
        + ', '.join(f'{name}: {files}' for name, files in missing.items())
    )


def test_msi_and_msix_allow_lists_agree_on_py_modules():
    lists = [allow_list(script) for script in SCRIPTS]
    py = [{name for name in names if name.endswith('.py')} for names in lists]
    assert py[0] == py[1], (
        f'build_msi.ps1 and build_msix.ps1 .py allow-lists differ: '
        f'only_msi={sorted(py[0]-py[1])} only_msix={sorted(py[1]-py[0])}'
    )
