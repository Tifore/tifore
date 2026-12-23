"""Exercise contributor setup in a new disposable repository without network access."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    with tempfile.TemporaryDirectory(prefix="tifore setup ") as tmp:
        base = Path(tmp)
        clone = base / "new checkout"
        clone.mkdir()
        (clone / "tools").mkdir()
        for source in [ROOT / ".gitflow", *sorted((ROOT / "tools").glob("*.py"))]:
            shutil.copyfile(source, clone / source.relative_to(ROOT))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GH_", "GITHUB_"))}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(base / "isolated.gitconfig"),
                   GIT_TERMINAL_PROMPT="0", PYTHONDONTWRITEBYTECODE="1")

        def run(*cmd):
            return subprocess.run(cmd, check=True, cwd=clone, env=env, text=True,
                                  stdout=subprocess.PIPE, timeout=60).stdout

        run("git", "init", "-q")
        setup = (sys.executable, "-B", "tools/tifore.py", "setup")
        config = clone / ".git" / "config"
        before = config.read_bytes()
        run(*setup, "--preview")
        if config.read_bytes() != before:
            raise RuntimeError("The preview changed Git configuration")
        run(*setup, "--yes")
        after = config.read_bytes()
        run(*setup, "--yes")
        values = run("git", "config", "--local", "--get-all", "alias.tifore").splitlines()
        if config.read_bytes() != after or len(values) != 1 or not values[0].endswith(" -B tools/tifore.py"):
            raise RuntimeError("Setup was not idempotent")
        if (base / "isolated.gitconfig").exists():
            raise RuntimeError("Unexpected global configuration")
        print(run("git", "tifore", "doctor"))
        print("Contributor alias verified in an isolated repository.")


if __name__ == "__main__":
    main()
