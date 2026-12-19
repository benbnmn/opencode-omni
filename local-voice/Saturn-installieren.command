#!/bin/bash
set -eu
cd "$(dirname "$0")"
exec /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 -I saturn.py
