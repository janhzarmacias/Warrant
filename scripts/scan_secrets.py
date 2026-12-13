"""Búsqueda básica de secretos en todo el historial de git. No sustituye a gitleaks (CI)."""
import re
import subprocess
import sys

PATTERNS = {
    "clave privada": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "clave de API": r"\b(sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,})\b",
    "token JWT": r"\beyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}",
}


def main() -> None:
    history = subprocess.run(["git", "log", "--all", "-p", "--no-color"], capture_output=True, check=True)
    added = [line for line in history.stdout.decode("utf-8", "replace").splitlines() if line.startswith("+")]
    found = [name for name, pattern in PATTERNS.items() if any(re.search(pattern, line) for line in added)]
    print(f"{len(added)} líneas revisadas · hallazgos: {found or 'ninguno'}")
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
