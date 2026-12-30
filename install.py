#!/usr/bin/env python3
"""Interactive installer. Run with python3 -I install.py from a trusted checkout."""
import os
import shutil
import subprocess
import sys
import hashlib
import platform
import ipaddress
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "recover.py"

def call(*args):
    subprocess.run(args, check=True)

def paint(text, inverse=False):
    if not sys.stdout.isatty() or "NO_COLOR" in os.environ or os.getenv("TERM") == "dumb":
        return text
    code = "30;103" if inverse else "93;40"
    return f"\033[1;{code}m{text}\033[0m"

def menu():
    width = max(30, min(58, shutil.get_terminal_size().columns - 2))
    def row(text="", inverse=False):
        print(paint(text.ljust(width), inverse))
    row("  poori   /   REMNAWAVE  3.4.11", True)
    row()
    row("  1   Barresi backup")
    row("  2   Nasb test | Nod-ha khamoosh")
    row("  3   Amade-sazi panel asli | Bedoone etesal")
    row()
    row("  4   Vaziyat-e servis-ha")
    row("  5   Barresi HTTPS va panel")
    row("  6   Tavaghof-e servis-ha")
    row()
    row("  7   Enteghal be panel asli va faal kardan-e nod-ha")
    row("  0   Khorooj")
    row()
    row("  Gozine 7: Avval panel ghabli ro khamoosh kon!", True)
    print()

def ask(label, default=""):
    value = input(paint(label + (f" [{default}]" if default else "") + " > ")).strip()
    return value or default

def setup():
    if not shutil.which("docker"):
        info = platform.freedesktop_os_release()
        if info.get("ID") != "ubuntu" or info.get("VERSION_ID") != "24.04":
            sys.exit("Avval Docker va Compose ro nasb kon. Nasb-e khodkar faghat Ubuntu 24.04.")
        key = Path("/etc/apt/keyrings/docker.asc")
        source = Path("/etc/apt/sources.list.d/docker.sources")
        if any(p.exists() or p.is_symlink() for p in (source, key, source.with_suffix(".list"))) or shutil.which("containerd"):
            sys.exit("Docker ya containerd peyda shod. Nasb ro dasti kamel kon.")
        if ask("Nasb-e Docker az manba-e rasmi? Baraye taeed DOCKER benevis") != "DOCKER":
            sys.exit("Laghv shod.")
        call("apt-get", "update")
        call("apt-get", "install", "-y", "--no-remove", "curl", "ca-certificates", "iproute2")
        call("install", "-m", "0755", "-d", str(key.parent))
        data = subprocess.check_output(["curl", "-fsS", "https://download.docker.com/linux/ubuntu/gpg"])
        if not data.startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----"):
            sys.exit("Kelid-e makhzan motabar nist.")
        arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
        with key.open("xb") as f:
            f.write(data)
        key.chmod(0o644)
        with source.open("x") as f:
            f.write("Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: noble\n"
                    f"Components: stable\nArchitectures: {arch}\nSigned-By: {key}\n")
        source.chmod(0o644)
        call("apt-get", "update")
        call("apt-get", "install", "-y", "--no-remove", "docker-ce", "docker-ce-cli",
             "containerd.io", "docker-buildx-plugin", "docker-compose-plugin")
        call("systemctl", "enable", "--now", "docker")
    call("docker", "compose", "version")
    call("docker", "info", "--format", "{{.ServerVersion}}")
    if not shutil.which("ss"):
        sys.exit("Avval iproute2 ro nasb kon.")

def main():
    if sys.argv[1:] == ["--preview"]:
        menu()
        return
    if sys.version_info < (3,10) or not sys.platform.startswith("linux") or os.geteuid():
        sys.exit("Linux, root va Python 3.10+ lazeme.")
    menu()
    choice = ask("Shomare ro entekhab kon", "1")
    if choice == "0":
        return
    actions = dict(zip("1234567", "check test stage status verify stop activate".split()))
    if choice not in actions:
        sys.exit("Laghv shod.")
    action = actions[choice]
    cmd = [sys.executable, "-I", str(ENGINE), action]
    if choice in "123":
        path = Path(ask("Masir-e backup-e motmaen", "/root/restore/backup.zip")).resolve(strict=True)
        if HERE in path.parents or not path.is_file():
            sys.exit("Backup ro biroon az pooshe-ye proje bezar.")
        cmd.append(str(path))
        if choice != "1":
            if Path("/opt/rw-recovery").exists():
                sys.exit("Nasb-e ghabli peyda shod. Gozine 4 ro bezan.")
            sha = ask("SHA256 file-e asli ro az computeret vared kon").lower()
            if path.stat().st_size > 512*1024**2 or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                sys.exit("Backup bozorg-e ya SHA256 yeki nist.")
            call(sys.executable, "-I", str(ENGINE), "check", str(path))
            domain = ask("Domain-e panel bedoone https").lower()
            ip = str(ipaddress.IPv4Address(ask("IPv4 omoomi server-e jadid")))
            cmd.extend(["--domain", domain, "--ip", ip, "--sha256", sha])
            if choice == "2":
                client = os.environ.get("SSH_CONNECTION", "").split()
                addr = ask("IPv4 omoomi moroorghar-e admin", client[0] if client else "")
                cmd.extend(["--allow", str(ipaddress.IPv4Address(addr))])
                if ask("Server-e khali: Enter | Test kenar-e container-haye dige ba manabe kafi: SHARED") == "SHARED":
                    cmd.append("--shared-test")
            else:
                cmd.extend(["--sub", ask("Domain-e joda baraye eshterak").lower()])
            print(paint(f"  poori  |  {action}  |  {domain}  |  {ip}  ", True))
            if ask("Baraye shoroo RESTORE benevis") != "RESTORE":
                sys.exit("Laghv shod.")
            setup()
    if choice == "6" and ask("Baraye tavaghof-e in proje STOP benevis") != "STOP":
        sys.exit("Laghv shod.")
    call(*cmd)

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, EOFError, KeyboardInterrupt) as exc:
        sys.exit(f"Motavaqef shod: {type(exc).__name__}. Masir, meghdarha va payam-e bala ro check kon.")
