# NEDAP Ground Station (NGS) · station/upload/ngs_upload/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line: python3 -m ngs_upload --config <settings.toml> [--dry-run]"""
import argparse
import sys

from . import config, run


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_upload', description='The NGS upload (docs/RETENTION.md).')
    ap.add_argument('--config', required=True, help='the station settings, e.g. station/config.local.toml')
    ap.add_argument('--dry-run', action='store_true', help='do everything except publishing')
    a = ap.parse_args(argv)
    cfg = config.load(a.config)
    return run.run(cfg, push=not a.dry_run)


if __name__ == '__main__':
    sys.exit(main())
