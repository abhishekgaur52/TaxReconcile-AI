#!/bin/sh
cd "$(dirname "$0")/frontend" && echo "Open http://127.0.0.1:5500" && python -m http.server 5500
