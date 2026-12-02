"""Builds the server startup script (user data) that installs YOUR website on every new server.

  Option A - your files go inside the script (best for a small site: HTML, CSS, JS, no big images):
      python build_user_data.py C:\\path\\to\\your\\site\\folder

  Option B - the server downloads your site from a PUBLIC GitHub repository (any size):
      python build_user_data.py --git https://github.com/YOU/YOUR-REPO.git
      python build_user_data.py --git https://github.com/YOU/YOUR-REPO.git --subdir docs      (if the site is in a sub-folder)

Creates  user-data-custom.sh  next to this file. Paste its contents into the User data box of your
launch template (a NEW template version). website.py must be in the same folder as this script.
"""
import argparse
import base64
import io
import pathlib
import re
import sys
import tarfile
import textwrap

LIMIT = 16384          # AWS allows at most 16 KB of user data
HERE = pathlib.Path(__file__).resolve().parent

HEADER = """#!/bin/bash
# EC2 "user data": runs once when a new server starts. Installs and starts YOUR website on port 8080.
dnf install -y python3-pip{git_pkg}
python3 -m pip install flask gunicorn
mkdir -p /opt/website/public
cat > /opt/website/website.py <<'PYEOF'
{website}
PYEOF
{site_step}
cat > /etc/systemd/system/website.service <<'EOF'
[Unit]
Description=Website behind the Traffic Manager
After=network.target

[Service]
WorkingDirectory=/opt/website
ExecStart=/usr/bin/python3 -m gunicorn -w 2 -b 0.0.0.0:8080 website:app
Restart=always

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now website
"""


def pack_folder(folder: pathlib.Path) -> str:
    if not (folder / "index.html").is_file():
        sys.exit(f"ERROR: there is no index.html directly inside {folder}")
    buf, count = io.BytesIO(), 0
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for p in sorted(folder.rglob("*")):
            rel = p.relative_to(folder)
            if any(part.startswith(".") or part == "node_modules" for part in rel.parts) or not p.is_file():
                continue
            tar.add(p, arcname=str(rel).replace("\\", "/"))
            count += 1
    print(f"Packed {count} files, {len(buf.getvalue())} bytes compressed")
    payload = "\n".join(textwrap.wrap(base64.b64encode(buf.getvalue()).decode(), 76))
    return f"base64 -d <<'B64' | tar xz -C /opt/website/public\n{payload}\nB64"


def git_step(url: str, subdir: str) -> str:
    if not re.fullmatch(r"https://[A-Za-z0-9._~:/@%+-]+", url) or not re.fullmatch(r"[A-Za-z0-9._/-]*", subdir):
        sys.exit("ERROR: the URL must be a plain https:// address and --subdir plain folder names only")
    src = f"/tmp/site/{subdir}".rstrip("/")
    return (f"git clone --depth 1 {url} /tmp/site\n"
            f"cp -r {src}/. /opt/website/public/\n"
            f"rm -rf /opt/website/public/.git")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", help="folder containing your index.html")
    ap.add_argument("--git", help="public GitHub repo URL (https://...)")
    ap.add_argument("--subdir", default="", help="folder inside the repo that holds index.html")
    a = ap.parse_args()
    if bool(a.folder) == bool(a.git):
        sys.exit("Give EITHER a folder OR --git <url>. Run with -h for examples.")

    website = (HERE / "website.py").read_text(encoding="utf-8")
    if "PYEOF" in website:
        sys.exit("ERROR: website.py must not contain the text PYEOF")
    step = pack_folder(pathlib.Path(a.folder).expanduser().resolve()) if a.folder else git_step(a.git, a.subdir)
    script = HEADER.format(git_pkg=" git" if a.git else "", website=website.rstrip("\n"), site_step=step)

    size = len(script.encode("utf-8"))
    if size > LIMIT:                                               # check BEFORE writing, so a too-big file never exists
        sys.exit(f"TOO BIG for AWS user data ({size} bytes, limit {LIMIT}). "
                 "Use the --git option instead (or remove large images/files). Nothing was written.")
    out = HERE / "user-data-custom.sh"
    with open(out, "w", encoding="utf-8", newline="\n") as f:     # LF line endings: CRLF would break the script on Linux
        f.write(script)
    print(f"Wrote {out}  ({size} of {LIMIT} bytes)")
    print("OK. Paste the contents of that file into the User data box of a NEW launch template version.")


if __name__ == "__main__":
    main()
