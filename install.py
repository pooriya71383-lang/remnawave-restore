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
    print(paint("  poori   /   REMNAWAVE MANAGER".ljust(46), True))
    for line in ["", "  NASB", "  1   Nasb-e panel az sefr + SSL",
                 "  2   Nasb-e panel ba backup + SSL", "",
                 "  MODIRIAT", "  3   Vaziyat-e panel", "  4   Barresi HTTPS",
                 "  5   Enteghal-e nod-ha az backup", "  6   Baz kardan-e panel bad az sakht-e admin",
                 "", "  0   Khorooj"]:
        print(paint(line.ljust(46)))
    print(paint(" " * 46, True))

def choose():
    while True:
        n = ask("Entekhab [0-6]")
        if n in ("0","1","2","3","4","5","6"):
            return n
        print("Yek adad az 0 ta 6 vared kon.")

def step(n,title):
    print("\n"+paint(f"  {n}/4  ",True)+" "+paint(" "+title+" "))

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
    cmd = [sys.executable, "-I", str(ENGINE)]
    if not sys.argv[1:]:
        menu()
        choice = choose()
        if choice == "0":
            return
        if choice in ("3","4","5","6"):
            return call(*cmd, {"3":"status","4":"verify","5":"activate","6":"publish"}[choice])
    if sys.argv[1:]:
        if sys.argv[1:] not in (["status"],["verify"],["activate"],["stop"]):
            sys.exit("poori.py [status | verify | activate | stop | --preview]")
        if sys.argv[1] == "stop" and ask("Baraye tavaghof STOP benevis") != "STOP":
            return
        return call(*cmd,sys.argv[1])
    if Path("/opt/rw-recovery").exists():
        print("Nasb-e ghabli peyda shod. Chizi avaz nemishe.")
        return call(*cmd,"status")
    fresh = choice == "1"
    if fresh:
        step(1,"Nasb-e jadid")
        client = os.environ.get("SSH_CONNECTION","").split()
        print("Ta sakht-e admin, faghat in IP va server be panel dastresi daran.")
        allow = str(ipaddress.IPv4Address(ask("IPv4 omoomi moroorghar-e admin",client[0] if client else "")))
    else:
        step(1,"Backup")
        path = Path(ask("Masir-e ZIP", "/root/restore/backup.zip")).expanduser().resolve()
        if HERE in path.parents or not path.is_file():
            sys.exit("ZIP peyda nashod. Backup ro biroon az pooshe-ye poori bezar.")
        if path.stat().st_size > 512*1024**2:
            sys.exit("ZIP az 512 MiB bozorgtare.")
        sha = ask("SHA256 file-e asli ro az computeret vared kon").lower()
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            sys.exit("SHA256 yeki nist. File ro dobare check kon.")
        call(*cmd,"check",str(path))
    step(2,"Domain va IP")
    import runpy
    engine = runpy.run_path(str(ENGINE))
    domain = engine["domain"](ask("Domain-e panel (bedoone https)").lower())
    conn = os.environ.get("SSH_CONNECTION","").split()
    try:
        addr = ipaddress.IPv4Address(conn[2])
        default = str(addr) if addr.is_global else ""
    except (IndexError,ValueError):
        default = ""
    ip = str(ipaddress.IPv4Address(ask("IPv4 omoomi server-e jadid",default)))
    engine["dns"](domain,ip)
    sub = "" if fresh else ask("Domain-e eshterak (ekhtiari, Enter = faghat panel)").lower()
    if sub:
        engine["domain"](sub)
        if sub == domain:
            sys.exit("Domain-e eshterak bayad joda bashe.")
    step(3,"Taeed")
    print(f"  Panel      https://{domain}/auth/login\n  IP         {ip}")
    if fresh:
        print("  Nasb az sefr | IP admin: "+allow)
    else:
        print("  ZIP        "+str(path))
        print("  Eshterak   "+(sub+" (bad az enteghal)" if sub else "Nadarad"))
        print("  Nod-ha     Khamoosh mimoonan")
    if ask("Baraye nasb INSTALL benevis | Enter = laghv") != "INSTALL":
        print("Laghv shod.")
        return
    step(4,"Nasb va rah-andazi")
    setup()
    if fresh:
        call(*cmd,"fresh","--domain",domain,"--ip",ip,"--allow",allow)
        print(paint("  Panel amade ast  ",True))
        print(f"  https://{domain}/")
        print("  Admin ro besaz. Baraye dastresi omoomi dobare ejra kon va 6 ro bezan.")
        return
    call(*cmd,"install",str(path),"--domain",domain,"--ip",ip,"--sha256",sha,"--sub",sub)
    print(paint("  NASB KAMEL SHOD  ",True))
    print(f"  https://{domain}/auth/login")
    print("  Nod-ha khamoosh hastan. Faghat bad az khamooshi-e panel ghabli enteghal bede.")

if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError) as exc:
        sys.exit(f"Khata: {exc}")
    except (subprocess.CalledProcessError, EOFError, KeyboardInterrupt):
        sys.exit("Motavaqef shod. Payam-e bala ro check kon.")
