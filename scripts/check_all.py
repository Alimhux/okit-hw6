"""Run the required checks in order and retain their real exit codes."""

import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "reports" / "after"
REPORT = OUTPUT / "static-analysis.md"


def module_command(module, *arguments):
    return [sys.executable, "-m", module, *arguments]


def append_report(title, command, result, note=""):
    # Plain Markdown paragraphs: no bold, code fences or syntax highlighting.
    lines = [title, "", "Команда: " + " ".join(command[2:]), ""]
    lines.extend([f"Код возврата: {result.returncode}.", "", note, ""])
    lines.extend(line + "  " for line in result.stdout.splitlines())
    with REPORT.open("a", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n\n")


def run_check(name, module, *arguments):
    command = module_command(module, *arguments)
    result = subprocess.run(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    (OUTPUT / f"{name}.txt").write_text(result.stdout, encoding="utf-8")
    append_report(name, command, result)
    print(f"{name}: {result.returncode}", flush=True)
    print(result.stdout, flush=True)
    return result


def bandit_fingerprint(result):
    filename = Path(result["filename"])
    if not filename.is_absolute():
        filename = ROOT / filename
    return {
        "file": str(filename.relative_to(ROOT)),
        "line": result["line_number"],
        "rule": result["test_id"],
        "severity": result["issue_severity"],
        "confidence": result["issue_confidence"],
        "message": result["issue_text"],
        "code": result["code"],
    }


def review_tests():
    expected = json.loads((ROOT / "tests-analysis-review.json").read_text())
    actual_hashes = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted((ROOT / "tests").rglob("*.py"))
    }
    if actual_hashes != expected["reviewed_test_hashes"]:
        print("Test files changed since the documented scanner review.")
        return False
    vulture = run_check("08_vulture_tests", "vulture", "tests")
    actual_lines = sorted(vulture.stdout.splitlines())
    if vulture.returncode != 3 or actual_lines != expected["vulture"]:
        print("Vulture tests: findings differ from the documented review.")
        return False
    bandit = run_check("09_bandit_tests", "bandit", "-q", "-r", "tests", "-f", "json")
    data = json.loads(bandit.stdout)
    if data["errors"]:
        print("Bandit could not parse some test files.")
        return False
    findings = [bandit_fingerprint(item) for item in data["results"]]
    findings.sort(key=lambda item: (item["file"], item["line"], item["rule"]))
    if bandit.returncode != 1 or findings != expected["bandit"]:
        print("Bandit tests: findings differ from the documented review.")
        return False
    with REPORT.open("a", encoding="utf-8") as stream:
        stream.write(
            "Разбор tests\n\n"
            "Сканеры tests завершились с ненулевыми кодами, указанными выше. "
            "Каждое замечание сверено с tests-analysis-review.json, "
            "объяснения приведены в REPORT.txt. Новое замечание, ошибка "
            "разбора или изменение списка останавливает проверку. "
            "Основные шесть проверок src принимают только код 0.\n\n"
        )
    return True


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat()
    run_url = "Локальный запуск"
    if os.environ.get("GITHUB_ACTIONS"):
        run_url = (
            f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
            f"/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        )
    REPORT.write_text(
        "Фактический отчёт\n\n"
        f"Время UTC: {timestamp}\n\n"
        f"Среда: Python {platform.python_version()}, {platform.platform()}\n\n"
        f"Запуск: {run_url}\n\n"
        f"Commit: {os.environ.get('GITHUB_SHA', 'локальная копия')}\n\n",
        encoding="utf-8",
    )
    with REPORT.open("a", encoding="utf-8") as stream:
        for package in (
            "black",
            "flake8",
            "flake8-cognitive-complexity",
            "pyrefly",
            "vulture",
            "bandit",
            "pytest",
        ):
            stream.write(f"{package}: {version(package)}  \n")
        stream.write("\n")
    results = []
    checks = [
        (
            "01_black",
            "black",
            "--check",
            "--diff",
            "src",
            "tests",
            "scripts",
            "vulture_whitelist.py",
        ),
        ("02_flake8", "flake8", "src", "--extend-ignore=CCR001"),
        (
            "03_complexity",
            "flake8",
            "src",
            "--max-cognitive-complexity=7",
            "--select=CCR001",
        ),
        ("04_pyrefly", "pyrefly", "check", "--python-interpreter-path", sys.executable),
        ("05_vulture", "vulture", "src", "vulture_whitelist.py"),
        ("06_bandit", "bandit", "-r", "src"),
        ("07_pytest", "pytest", "-q", "--junitxml=reports/after/pytest.xml"),
    ]
    for name, module, *arguments in checks:
        result = run_check(name, module, *arguments)
        results.append({"check": name, "returncode": result.returncode})
        (OUTPUT / "results.json").write_text(json.dumps(results, indent=2))
        if result.returncode:
            return result.returncode
    if not review_tests():
        return 1
    hashes = {}
    for directory in ("src", "tests", "scripts"):
        for path in sorted((ROOT / directory).rglob("*.py")):
            hashes[str(path.relative_to(ROOT))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    for relative in (
        ".flake8",
        "pyrefly.toml",
        "pytest.ini",
        "requirements.txt",
        "requirements-ci.txt",
        "vulture_whitelist.py",
        "tests-analysis-review.json",
        ".github/workflows/static-analysis.yml",
    ):
        hashes[relative] = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
    (OUTPUT / "checked-files.json").write_text(json.dumps(hashes, indent=2))
    with REPORT.open("a", encoding="utf-8") as stream:
        stream.write("Все шесть основных проверок и pytest завершились с кодом 0.\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(REPORT.read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
