#!/usr/bin/env python3
"""
Gera o pacote autocontido das 14 salas: dist/kiosk-sala-bundle/ (+ .zip) pronto para pendrive.
Uso: python3 kiosk-sala/build_sala_bundle.py [--api-url https://portaria.cooperativaeducacionalsarom.com]
"""

from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FILES = ["install_windows.ps1", "install_linux.sh", "kiosk-sala.service", "README_INSTALACAO_SALAS.md"]


def build(out_dir: Path, api_url: str, make_zip: bool = True) -> Path:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    shutil.copy2(HERE / "kiosk_agent.py", out_dir / "kiosk_agent.py")
    for name in FILES:
        text = (HERE / "bundle" / name).read_text(encoding="utf-8").replace("__DEFAULT_API_URL__", api_url)
        newline = "\r\n" if name.endswith(".ps1") else "\n"
        # PowerShell 5 exige BOM para acentuação correta
        encoding = "utf-8-sig" if name.endswith(".ps1") else "utf-8"
        (out_dir / name).write_text(text, encoding=encoding, newline=newline)
    (out_dir / "install_linux.sh").chmod(0o755)
    digest = hashlib.sha256((out_dir / "kiosk_agent.py").read_bytes()).hexdigest()
    (out_dir / "VERSION.txt").write_text(
        f"CES Sarom kiosk-sala bundle\ngerado={datetime.now().isoformat(timespec='seconds')}\n"
        f"api_url={api_url}\nkiosk_agent.py sha256={digest}\n",
        encoding="utf-8",
    )
    if make_zip:
        shutil.make_archive(str(out_dir), "zip", root_dir=out_dir.parent, base_dir=out_dir.name)
    return out_dir


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--api-url", default="https://portaria.cooperativaeducacionalsarom.com")
    p.add_argument("--out", default=str(ROOT / "dist" / "kiosk-sala-bundle"))
    args = p.parse_args()
    out = build(Path(args.out), args.api_url.rstrip("/"))
    print(f"Pacote gerado em {out} (+ {out}.zip):")
    for f in sorted(out.iterdir()):
        print(f"  {f.name:<28} {f.stat().st_size:>7} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
