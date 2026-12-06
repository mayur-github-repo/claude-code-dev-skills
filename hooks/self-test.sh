#!/usr/bin/env bash
# Self-test for the plugin's scripts: the post-edit hook and the defect-history script.
# Usage: hooks/self-test.sh            (from anywhere; needs python3 and git)
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m unittest discover -s tests -p 'test_*.py' -v
