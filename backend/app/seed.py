"""python -m app.seed  -> writes upload-ready SYNTHETIC CSVs to ../sample_data and prints the demo scenarios."""
import os
from .core.synth import write_sample_csvs
out = os.path.join(os.path.dirname(__file__), "..", "..", "sample_data")
for p in write_sample_csvs(out):
    print("wrote", os.path.relpath(p))
print("\nDemo tokens: demo-meena (merchant), demo-imran (gig worker), demo-partner (partner console)")
