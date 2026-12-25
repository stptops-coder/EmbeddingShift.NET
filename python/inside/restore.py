"""Restore this example's Python environment and BERT files. Never trains a model."""
import argparse
import os
import subprocess
import sys
import venv

from train import CFG, FILES, ROOT, ensure_files

ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQUIREMENTS = ROOT / "requirements-full.txt"
CPU = "https://download.pytorch.org/whl/cpu"
MODEL = ROOT / "model"


def restore_packages():
    pins = [s.strip() for s in REQUIREMENTS.read_text(encoding="utf-8").splitlines()
            if s.strip() and not s.lstrip().startswith("#")]
    torch, = [pin for pin in pins if pin.startswith("torch==")]
    if not PYTHON.is_file():
        if ENV.exists() and any(ENV.iterdir()):
            raise SystemExit("Incomplete .venv folder. Inspect it before retrying.")
        venv.EnvBuilder(with_pip=True).create(ENV)
    if not (ENV / "pyvenv.cfg").is_file():
        raise SystemExit("Expected a local virtual environment.")
    pip = [str(PYTHON), "-m", "pip", "--require-virtualenv",
           "--disable-pip-version-check"]
    # Install only the CPU binary from the PyTorch index. Let pip resolve
    # its dependencies together with the other packages from the default index.
    subprocess.run(pip + ["install", "--no-deps", "--only-binary=:all:",
                          "--index-url", CPU, torch], check=True)
    subprocess.run(pip + ["install", "--only-binary=:all:", "-r", str(REQUIREMENTS)],
                   check=True)
    subprocess.run(pip + ["check"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-model", action="store_true",
                      help="Verify model files offline. No download or installation.")
    mode.add_argument("--model-only", action="store_true",
                      help="Download missing model files only, then verify SHA-256.")
    args = parser.parse_args()
    packages = not (args.model_only or args.check_model)
    if packages and (sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32):
        raise SystemExit("For this package set use 64-bit Python 3.12. On Windows: py -3.12 restore.py")
    missing = [name for name in FILES if not (MODEL / name).is_file()]
    if missing and args.check_model:
        raise SystemExit("Missing: " + ", ".join(missing))
    if missing:
        print("Downloading missing BERT files:", ", ".join(missing), flush=True)
    ensure_files(MODEL, download=not args.check_model)
    print(f"OK. {len(FILES)} model files verified. {CFG['model']} @ {CFG['revision']}", flush=True)
    if packages:
        restore_packages()
        print(f'Environment ready. Run "{PYTHON}" train.py from the example folder.')


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Restore failed: {error}") from error
