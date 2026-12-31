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


def main():
    stdlib = getattr(sys, "stdlib_module_names", None)
    if stdlib is None:
        print("::warning::this Python cannot list the standard library, skipping")
        return 0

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
