import sys
from pathlib import Path

from . import write

if len(sys.argv) != 3:
    sys.exit("usage: python -m keel_reviews.client <reviews.json> <output folder>")
write(Path(sys.argv[1]), Path(sys.argv[2]))
