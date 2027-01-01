"""Compare the two published installation guides with the stable product release."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REPO = "NexusFox88/Hexagon"
BASE = f"https://github.com/{REPO}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate(release, installer, pages):
    tag = release["tag_name"]
    require(not release["draft"] and not release["prerelease"]
            and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag), "Expected a stable application release")
    pins = {asset["name"]: asset["digest"] for asset in release["assets"]}
    sha = hashlib.sha256(installer).hexdigest()
    require(pins["install.sh"] == "sha256:" + sha, "Unexpected installer digest")
    archive = pins["hexagon-boxlite-linux-x64.tar.gz"]
    require(re.fullmatch("sha256:[a-f0-9]{64}", archive), "Missing Linux digest")
    lines = installer.decode().splitlines()
    require(f"pinned_tag='{tag}'" in lines and f"pinned_digest='{archive[7:]}'" in lines,
            "Release installer does not pin the published archive")
    first = None
    for locale, text in pages.items():
        blocks = re.findall(r"^```bash\n(.*?)^```$", text, flags=re.M | re.S)
        for platform in ("Linux", "macOS"):
            require(f'href="#{platform.lower()}"' in text and f"### {platform}\n" in text,
                    f"{locale} missing {platform} installation target")
        require(len(blocks) == 2, f"{locale} expected Linux and Mac commands")
        linux, mac = blocks
        require(f"{BASE}/releases/tag/{tag})" in text, f"{locale} stale release link")
        require(f"{BASE}/releases/download/{tag}/install.sh -o install.sh" in linux,
                f"{locale} stale installer URL")
        verify = f"echo '{sha}  install.sh' | sha256sum -c -"
        require("set -eu" in linux and verify in linux and "bash install.sh" in linux
                and linux.index(verify) < linux.index("bash install.sh"),
                f"{locale} installer verification missing or stale")
        require(f"git clone --depth 1 --branch {tag} {BASE}.git" in mac, f"{locale} stale Mac source")
        require("HEXAGON_TELEMETRY=0" in text.split("```bash")[0],
                f"{locale} explain opt-out before running commands")
        require(first is None or blocks == first, "Installation commands differ by language")
        first = blocks
    print(f"Verified installer, archive pin and both guides for {tag}")


def main():
    # Never execute the downloaded script. Only the API receives the workflow token.
    release = json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{REPO}/releases/latest"], timeout=30
    ))
    tag = release["tag_name"]
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag), "Check latest application tag")
    with urllib.request.urlopen(f"{BASE}/releases/download/{tag}/install.sh", timeout=30) as response:
        installer = response.read(1024 * 1024)
    validate(release, installer, {lang: (ROOT / lang / "start/local.mdx").read_text()
                                  for lang in ("en", "zh-CN")})


if __name__ == "__main__":
    main()
