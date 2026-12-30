#!/usr/bin/env python3
"""poori | Remnawave restore"""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().with_name("install.py")), run_name="__main__")
