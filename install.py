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

def ask(label, default=""):
    value = input(label + (f" [{default}]" if default else "") + " > ").strip()
    return value or default

def setup():
    if not shutil.which("docker"):
        info = platform.freedesktop_os_release()
        if info.get("ID") != "ubuntu" or info.get("VERSION_ID") != "24.04":
            sys.exit("Install Docker Engine and Compose first. Auto-install supports Ubuntu 24.04.")
        key = Path("/etc/apt/keyrings/docker.asc")
        source = Path("/etc/apt/sources.list.d/docker.sources")
        if any(p.exists() or p.is_symlink() for p in (source, key, source.with_suffix(".list"))) or shutil.which("containerd"):
            sys.exit("Existing Docker/containerd setup found. Complete installation manually.")
        if ask("نصب Docker از مخزن رسمی روی اوبونتو؟ برای تأیید DOCKER بنویس") != "DOCKER":
            sys.exit("Cancelled")
        call("apt-get", "update")
        call("apt-get", "install", "-y", "--no-remove", "curl", "ca-certificates", "iproute2")
        call("install", "-m", "0755", "-d", str(key.parent))
        data = subprocess.check_output(["curl", "-fsS", "https://download.docker.com/linux/ubuntu/gpg"])
        if not data.startswith(b"-----BEGIN PGP PUBLIC KEY BLOCK-----"):
            sys.exit("Unexpected repository key")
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
        sys.exit("Install iproute2 first.")

def main():
    if sys.version_info < (3,10) or not sys.platform.startswith("linux") or os.geteuid():
        sys.exit("Use Linux root and Python 3.10+")
    print("Remnawave | ZIP restore\n1  بررسی بکاپ\n2  تست با نودهای خاموش\n3  آماده‌سازی اصلی بدون اتصال\n"
          "4  وضعیت\n5  بررسی HTTPS\n6  توقف\n7  انتقال اصلی و فعال‌سازی نودها")
    choice = ask("شماره گزینه", "1")
    actions = dict(zip("1234567", "check test stage status verify stop activate".split()))
    if choice not in actions:
        sys.exit("Cancelled")
    action = actions[choice]
    cmd = [sys.executable, "-I", str(ENGINE), action]
    if choice in "123":
        path = Path(ask("مسیر بکاپ مورد اعتماد", "/root/restore/backup.zip")).resolve(strict=True)
        if HERE in path.parents or not path.is_file():
            sys.exit("Keep the backup outside this repository.")
        cmd.append(str(path))
        if choice != "1":
            if Path("/opt/rw-recovery").exists():
                sys.exit("Existing recovery detected. Use status.")
            sha = ask("SHA256 فایل اصلی روی کامپیوتر خودت").lower()
            if path.stat().st_size > 512*1024**2 or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                sys.exit("Backup too large or SHA256 mismatch.")
            call(sys.executable, "-I", str(ENGINE), "check", str(path))
            domain = ask("دامنه پنل بدون https").lower()
            ip = str(ipaddress.IPv4Address(ask("IPv4 عمومی سرور جدید")))
            cmd.extend(["--domain", domain, "--ip", ip, "--sha256", sha])
            if choice == "2":
                client = os.environ.get("SSH_CONNECTION", "").split()
                addr = ask("IPv4 عمومی مرورگر مدیر", client[0] if client else "")
                cmd.extend(["--allow", str(ipaddress.IPv4Address(addr))])
                if ask("برای تست کنار کانتینرهای دیگر فقط پس از بررسی منابع SHARED بنویس، وگرنه Enter بزن") == "SHARED":
                    cmd.append("--shared-test")
            else:
                cmd.extend(["--sub", ask("دامنه مستقل اشتراک").lower()])
            print(action, domain, ip)
            if ask("برای شروع RESTORE بنویس") != "RESTORE":
                sys.exit("Cancelled")
            setup()
    if choice == "6" and ask("برای توقف همین پروژه STOP بنویس") != "STOP":
        sys.exit("Cancelled")
    call(*cmd)

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, EOFError, KeyboardInterrupt) as exc:
        sys.exit(f"Stopped: {type(exc).__name__}. Check paths, values and output above.")
