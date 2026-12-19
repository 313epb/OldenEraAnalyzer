"""Installed releases share recordings across app versions."""
import os
from pathlib import Path

APP = Path(__file__).resolve().parent
DATA = Path(os.environ.get('OE_DATA_DIR', APP))
