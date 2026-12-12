"""Discover and run backend, integration, and intelligence tests together."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent
loader = unittest.TestLoader()
suite = unittest.TestSuite()
for group in ("backend", "integration", "intelligence"):
    suite.addTests(loader.discover(str(ROOT / group), pattern="test_*.py", top_level_dir=str(ROOT / group)))
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
