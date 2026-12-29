"""Build and smoke-test an installed wheel outside the source checkout."""

from __future__ import annotations

import os
import subprocess
import sys
import venv
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts._project import ROOT, temporary_prefix

_SMOKE = """
from importlib.metadata import version
from pathlib import Path
from scope_markers.api import DiscoveryResult, ProcessingResult, discover_python_files, process_file
from scope_markers.api import __version__, format_source, strip_markers, format_markdown_source
assert __version__ == version("scope-markers")
source = "def example():\\n    return 1\\n"
formatted = format_source(source)
assert "####" in formatted
assert format_source(formatted) == formatted
assert strip_markers(formatted) == source
root = Path("sample")
root.mkdir()
path = root / "example.py"
path.write_text(source, encoding="utf-8")
assert discover_python_files([path]) == DiscoveryResult([path], [])
(root / ".gitignore").write_text("example.py\\n", encoding="utf-8")
assert discover_python_files([root]) == DiscoveryResult([], [])
assert discover_python_files([root], respect_ignores=False) == DiscoveryResult([path], [])
result = process_file(path, fix=False)
assert isinstance(result, ProcessingResult) and result.changed and result.error is None
assert "####" in format_markdown_source("```python\\n" + source + "```\\n")
"""


def main() -> int:
    """Verify wheel packaging without reusing stale distribution artifacts."""
    with TemporaryDirectory(prefix=temporary_prefix("wheel")) as output:
        built = subprocess.run(
            [
                sys.executable,
                "-m",
                "build",
                "--wheel",
                # noinspection SpellCheckingInspection
                "--outdir",
                output,
            ],
            cwd=ROOT,
            check=False,
        ).returncode
        if built:
            return built
        ####
        environment = Path(output) / "consumer"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        (wheel,) = Path(output).glob("*.whl")
        installed = subprocess.run(
            [str(python), "-I", "-m", "pip", "install", str(wheel)],
            cwd=output,
            check=False,
        ).returncode
        if installed:
            return installed
        ####
        executable = python.with_name("scope-markers.exe" if sys.platform == "win32" else "scope-markers")
        source = b"if ready: run()\n"
        # The CI runner puts the checkout on PYTHONPATH. Exercise only the wheel here.
        consumer_env = os.environ.copy()
        consumer_env.pop("PYTHONPATH", None)
        filtered = subprocess.run(
            [str(executable), "--isolated", "--stdin-filename", "buffer.py", "-"],
            cwd=output,
            env=consumer_env,
            input=source,
            stdout=subprocess.PIPE,
            check=False,
        )
        if filtered.returncode or filtered.stdout != source + b"####\n":
            print("Installed scope-markers stdin smoke test failed", file=sys.stderr)
            return 1
        ####
        for arguments in (("-m", "scope_markers", "--help"), ("-m", "scope_markers", "--version"), ("-c", _SMOKE)):
            result = subprocess.run(
                [str(python), "-I", *arguments],
                cwd=output,
                check=False,
            ).returncode
            if result:
                return result
            ####
        ####
        return 0
    ####
####


if __name__ == "__main__":
    raise SystemExit(main())
####
