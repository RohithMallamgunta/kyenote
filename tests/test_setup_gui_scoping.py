"""setup_gui.ps1 stuck at "Overall 95% / Registering Kyenote with Windows" (Dec 1).

Show-Done had a parameter named $ok. PowerShell variable names ignore case and a function
sees its caller's variables, so inside Show-Done (and Set-Step, called from it) $Ok, the
green colour, was the boolean $true. `ForeColor = $true` threw, the timer's try/catch
swallowed it, and the window never reached the Finish screen even though the install and
the options had succeeded. Guard: no function parameter or tick-local variable may reuse
(in any case) the name of a script-level variable.
"""

from __future__ import annotations

import re
from pathlib import Path

PS1 = Path(__file__).resolve().parent.parent / "scripts" / "setup_gui.ps1"


def _script_level_names(text: str) -> set[str]:
    names = set()
    for line in text.splitlines():
        m = re.match(r"^\$([A-Za-z_]\w*)\s*=", line)  # assigned at column 0: script scope
        if m:
            names.add(m.group(1).lower())
    return names


def _function_params(text: str) -> dict[str, list[str]]:
    out = {}
    for m in re.finditer(r"^function\s+([\w-]+)\s*\(([^)]*)\)", text, re.M):
        out[m.group(1)] = [p.lower() for p in re.findall(r"\$([A-Za-z_]\w*)", m.group(2))]
    return out


def test_no_parameter_shadows_a_script_variable() -> None:
    text = PS1.read_text(encoding="utf-8")
    script_names = _script_level_names(text)
    assert {"ok", "bad", "ink", "timer", "log"} <= script_names
    clashes = {fn: [p for p in params if p in script_names] for fn, params in _function_params(text).items()}
    assert not {fn: c for fn, c in clashes.items() if c}, clashes


def test_show_done_does_not_take_ok() -> None:
    text = PS1.read_text(encoding="utf-8")
    assert re.search(r"function Show-Done\(\[bool\]\$installed", text)
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"\$ok\b", code)  # lower-case $ok anywhere would shadow the $Ok colour


def test_tick_errors_are_logged_not_swallowed() -> None:
    text = PS1.read_text(encoding="utf-8")
    tick = text[text.index("$timer.Add_Tick({"):text.index("# Runs a helper")]
    assert "Setup window error" in tick
    assert "} catch { }\n})" not in tick
