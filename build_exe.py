"""Build standalone Windows desktop application via PyInstaller (OneDrive-safe)."""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> None:
    tmp_base = Path(tempfile.gettempdir()) / "TaiwanMapExplorer_pyi"
    work_dir = tmp_base / "build"
    dist_tmp = tmp_base / "dist"
    final_dist = ROOT / "dist" / "TaiwanMapExplorer"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--workpath",
        str(work_dir),
        "--specpath",
        str(work_dir),
        "--distpath",
        str(dist_tmp),
        "--name",
        "TaiwanMapExplorer",
        "--icon",
        str(ROOT / "assets" / "icon.ico"),
        "--add-data",
        f"{ROOT / 'web'};web",
        "--add-data",
        f"{ROOT / 'data'};data",
        "--add-data",
        f"{ROOT / 'assets'};assets",
        "--hidden-import",
        "bottle",
        "--hidden-import",
        "webview",
        "--hidden-import",
        "clr",
        str(ROOT / "main.py"),
    ]
    print("Running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    # Mirror safely into workspace dist/TaiwanMapExplorer (avoids OneDrive rmtree locks)
    final_dist.mkdir(parents=True, exist_ok=True)
    rc = subprocess.run(
        ["robocopy", str(dist_tmp / "TaiwanMapExplorer"), str(final_dist), "/MIR", "/NFL", "/NDL", "/NJH", "/NJS", "/R:3", "/W:1"],
        check=False,
    )
    if rc.returncode >= 8:
        raise RuntimeError(f"robocopy failed with exit code {rc.returncode}")

    exe_path = final_dist / "TaiwanMapExplorer.exe"
    print(f"\nBuild complete! Executable: {exe_path}")


if __name__ == "__main__":
    main()
