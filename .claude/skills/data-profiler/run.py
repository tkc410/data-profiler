#!/usr/bin/env python3
"""CLI wrapper for the data-profiler skill: profile a CSV or JSON file.

    run.py <file>              # raw profile as JSON (default)
    run.py <file> --json       # raw profile as JSON
    run.py <file> --markdown   # model-free data profile
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from dataprofiler import narrate, profile_file  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--json", action="store_true", help="raw profile as JSON (default)")
    g.add_argument("--markdown", action="store_true", help="model-free data profile")
    a = ap.parse_args()
    data = profile_file(a.file)
    print(narrate(data) if a.markdown else json.dumps(data, indent=2, default=str))


if __name__ == "__main__":
    main()
