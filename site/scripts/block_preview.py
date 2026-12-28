"""Use the packaged gate and isolated fixture to record four scripted outcomes."""
import json
from pathlib import Path
import sys

launcher = Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(launcher))
from butdidit.scope_demo import demo

print(json.dumps(demo(stop="block"), sort_keys=True))
