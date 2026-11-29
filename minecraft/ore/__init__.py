"""Standalone Minecraft Ore renderer; no documentation framework runtime."""
from pathlib import Path
import sys
_vendor=Path(__file__).resolve().parents[2]/'.ore-vendor'
if _vendor.is_dir():sys.path.insert(0,str(_vendor))
