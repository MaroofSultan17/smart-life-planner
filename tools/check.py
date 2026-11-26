import subprocess
import sys

commands = [
    [sys.executable, "-m", "ruff", "check", "."],
    [sys.executable, "-m", "ruff", "format", "--check", "."],
    [sys.executable, "web/manage.py", "check"],
    [sys.executable, "web/manage.py", "makemigrations", "--check", "--dry-run"],
    [
        sys.executable,
        "web/manage.py",
        "spectacular",
        "--file",
        "/tmp/schema.yaml",
        "--validate",
        "--fail-on-warn",
    ],
    [sys.executable, "-m", "pytest"],
]
for command in commands:
    subprocess.run(command, check=True)
