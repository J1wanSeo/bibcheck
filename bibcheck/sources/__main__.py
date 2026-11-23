"""Diagnostic source lookup: python3 -m bibcheck.sources INPUT --keys a,b."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path
from ..bibparse import parse
from . import lookup


def main():
    """Print every matching record for requested keys, including absent-key notices."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input')
    parser.add_argument('--keys', default='')
    parser.add_argument('--cache-dir', default='bibcheck/.cache/http')
    args = parser.parse_args()
    entries = {e['key']: e for e in parse(Path(args.input).read_text())}
    for key in args.keys.split(',') if args.keys else entries:
        print('\n' + key, flush=True)
        if key not in entries:
            print('  key absent from ' + args.input, flush=True)
            continue
        records = lookup(entries[key], args.cache_dir)
        for record in records:
            print(json.dumps(asdict(record), ensure_ascii=False), flush=True)
        if not records:
            print('  no records found', flush=True)


if __name__ == '__main__':
    main()
