#!/usr/bin/env python3
"""Every script the gate runs must import only the standard library.

Why this exists
---------------
On 7 Dec the gate went green locally and red in CI one minute later. The
cause was one line: a check I had just added imported PyYAML. This workspace
has PyYAML; the CI runner installs nothing at all, so the gate died at
"import yaml" after six steps had already passed.

That is the precise failure the gate exists to prevent -- a green tick here
that means nothing there. A gate that can pass locally and fail in CI for an
environment reason is not a gate, so the environment difference gets checked
too, before the push rather than after it.

If a script genuinely needs a package, the honest fix is to add the install
step to pr-check.yml AND to the refresh workflows, and to add the package to
INSTALLED_IN_CI below. Not to hope the runner happens to have it.
"""
import ast
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"

# Packages pr-check.yml actually installs. It installs nothing today, so this
# is empty on purpose -- keep it that way unless the workflow changes too.
INSTALLED_IN_CI = {"yaml"}   # pyyaml, installed by pr-check.yml and both refresh workflows


def scripts_the_gate_runs():
    text = (SCRIPTS / "gate.py").read_text()
    return [SCRIPTS / m for m in re.findall(r'"scripts/([A-Za-z0-9_.-]+\.py)"', text)]


def imports_of(path):
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            for a in node.names:
                found.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


def is_local(name):
    # Modules loaded from this folder, including the ones pulled in with
    # importlib by filename (net, offer_rules, page_shell).
    return (SCRIPTS / (name + ".py")).exists() or (SCRIPTS / name).is_dir()


# Import name -> the name pip installs it under, where they differ.
PIP_NAME = {"yaml": "pyyaml", "PIL": "pillow"}


def third_party(path, stdlib, seen=None):
    """Packages a script needs, following the scripts it imports from here."""
    seen = set() if seen is None else seen
    if path in seen or not path.exists():
        return set()
    seen.add(path)
    need = set()
    for name in imports_of(path):
        if name in stdlib:
            continue
        if is_local(name):
            need |= third_party(SCRIPTS / (name + ".py"), stdlib, seen)
            continue
        need.add(name)
    return need


def workflows_missing_installs(stdlib):
    """Every workflow that runs a script must install what that script imports.

    31 Dec 2026: check-workflows.py began importing yaml. pr-check.yml installs
    pyyaml, so the gate passed -- but health-check.yml runs the same script and
    installs only playwright, so the daily self-check failed the next morning.
    The check above only looked at the gate's own workflow. This looks at all
    of them.
    """
    bad = []
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        installs = " ".join(re.findall(r"pip3? install[^\n]*", text)).lower()
        runs = set(re.findall(
            r"python3?\s+(?:-\S+\s+)*scripts/([A-Za-z0-9_.-]+\.py)", text))
        # 31 Dec, again: amazon-shelf-check.yml runs gate.py, and gate.py runs
        # check-workflows.py, which needs yaml. Only the direct command was
        # looked at, so the shelf check went red on a missing install that this
        # very check exists to catch. Follow the scripts gate.py runs too.
        if "gate.py" in runs:
            runs |= {p.name for p in scripts_the_gate_runs()}
        for script in sorted(runs):
            for name in sorted(third_party(SCRIPTS / script, stdlib)):
                pip = PIP_NAME.get(name, name).lower()
                if not re.search(r"(?<![\w-])" + re.escape(pip) + r"(?![\w-])", installs):
                    bad.append((wf.name, script, name, pip))
    return bad


def main():
    stdlib = getattr(sys, "stdlib_module_names", None)
    if stdlib is None:
        print("::warning::this Python cannot list the standard library, skipping")
        return 0

    missing = workflows_missing_installs(stdlib)
    if missing:
        print("::error::a workflow runs a script without installing what it imports")
        for wf, script, name, pip in missing:
            print("    %-26s runs %-28s which imports %s -- add: pip install %s"
                  % (wf, script, name, pip))
        return 1
    print("OK  every workflow installs the packages its scripts import\n")

    targets = scripts_the_gate_runs()
    if not targets:
        print("::error::found no scripts in gate.py -- has its shape changed?")
        return 1

    bad = []
    for path in sorted(set(targets)):
        if not path.exists():
            bad.append((path.name, "(missing file)"))
            continue
        for name in sorted(imports_of(path)):
            if name in stdlib or is_local(name) or name in INSTALLED_IN_CI:
                continue
            bad.append((path.name, name))

    print("checked %d scripts the gate runs" % len(set(targets)))
    if not bad:
        print("\nOK  every one of them imports only the standard library")
        return 0

    print("\n::error::a script the gate runs needs a package CI does not have")
    for script, name in bad:
        print("    %-34s imports %s" % (script, name))
    print(
        "\n  pr-check.yml installs nothing, so this passes here and fails\n"
        "  there -- which is how the gate went green locally and red in CI\n"
        "  on 7 Dec. Either rewrite the script to use the standard library,\n"
        "  or add the install step to pr-check.yml and both refresh\n"
        "  workflows and list the package in INSTALLED_IN_CI in this script.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
