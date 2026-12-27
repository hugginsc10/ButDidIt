"""Record the scripted examples from the actual downloadable archive."""
import json
from pathlib import Path
import sys

launcher = Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(launcher))
from butdidit import check_stop
from butdidit.scope_demo import demo

examples = demo(stop="buried")
print(json.dumps({name: dict(trace=trace, result=check_stop(trace))
                  for name, trace in examples.items()}, sort_keys=True))
