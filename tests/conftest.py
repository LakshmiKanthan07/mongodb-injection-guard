"""The dataset is not redistributed, so its tests are skipped where it is absent (for example in CI)."""
from src import config

collect_ignore = [] if config.RAW_FILE.exists() else ["test_dataset.py", "test_detectors.py", "test_adversarial.py"]
