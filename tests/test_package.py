"""The Arch package (D-195): one version everywhere, and every file that it installs is there."""

import re
import subprocess
import tomllib
from pathlib import Path

import vodlore

REPO = Path(__file__).resolve().parent.parent
RECIPE = (REPO / "dist/PKGBUILD").read_text(encoding="utf-8")


def field(name):
    return re.search(rf"(?m)^{name}=(\S+)", RECIPE)[1]


def test_one_version():
    version = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    lock = {p["name"]: p["version"] for p in tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))["package"]}
    assert vodlore.__version__ == version == lock["vodlore"]
    # pacman ranks 0.6.0.dev1 above 0.6.0, and 0.6.0dev1 below it
    assert field("pkgver") == version.replace(".dev", "dev").replace("-", "")


def test_what_it_needs_is_what_the_program_needs():
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    needs = re.findall("\x27([^\x27]+)\x27", re.search(r"(?m)^depends=\((.*)\)", RECIPE)[1])
    assert {"python-" + re.match("[a-z0-9-]+", d)[0] for d in project["dependencies"]} == {n for n in needs if n.startswith("python-")}
    assert {"python", "yt-dlp", "ffmpeg", "curl"} <= set(needs)


def test_every_file_it_installs_is_there():
    body = RECIPE[RECIPE.index("package() {"):]
    files = [f for line in re.findall(r"install -Dm644 (.*) -t ", body) for f in line.split()]
    assert len(files) == 4 and all((REPO / f).is_file() for f in files)


def test_the_folder_of_the_package_is_no_part_of_the_repo():
    done = subprocess.run(["git", "check-ignore", "dist/vodlore-1.tar.gz", "dist/src/a", "dist/PKGBUILD", "dist/.gitignore"],
                          cwd=REPO, capture_output=True, text=True)
    assert done.stdout.split() == ["dist/vodlore-1.tar.gz", "dist/src/a"]

