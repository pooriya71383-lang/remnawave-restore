#!/usr/bin/env bash
set -euo pipefail
umask 077
if (( EUID != 0 )); then echo 'Ba root ejra kon.' >&2; exit 1; fi
if ! command -v python3 >/dev/null; then
    apt-get update
    apt-get install -y python3 ca-certificates
fi
dir=$(mktemp -d /root/poori.XXXXXXXX)
base=https://raw.githubusercontent.com/pooriya71383-lang/remnawave-restore/main
for f in install.py recover.py poori.py; do
    curl -fsSL --retry 2 --proto '=https' --proto-redir '=https' "$base/$f" -o "$dir/$f"
done
cd "$dir"
sha256sum --check --status <<'FILES' || { echo 'File-ha yeki nistan. Dobare emtehan kon.' >&2; exit 1; }
c1606ac1a1b1606474cafbae10161bbcd796d643735dfd4417d0f788869a853c  install.py
51f561785deabc9b5b8ea5bb082f6972b765daeb99249e5f74f418ee7369b019  recover.py
37c17b45bcd7d4a94108b6e65bb5144d7f2c66872dbcba4808e94fc92882091e  poori.py
FILES
echo "Masir-e poori: $dir"
exec python3 -I "$dir/poori.py" "$@"
