"""Writes the API's OpenAPI document, from which the dashboard's types are generated.

python scripts/openapi.py ../frontend/openapi.json
"""

import json
import sys
from pathlib import Path

from evalforge.api.app import create_app

Path(sys.argv[1]).write_text(json.dumps(create_app().openapi(), indent=2, sort_keys=True), encoding="utf-8")
