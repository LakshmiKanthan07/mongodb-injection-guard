"""Seeds and paths shared by every stage."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 42
RAW_FILE = ROOT / "data/raw/No-SQL_Gen-v1.0/capnmav77-No-SQL_Gen-97105e7/finaldataset.json"
PROCESSED = ROOT / "data/processed"
BENIGN_PER_MALICIOUS = 5  # keeps benign the majority, as in real traffic
SPLITS = {"train": 0.6, "validation": 0.2, "test": 0.2}
