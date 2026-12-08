#!/usr/bin/env python3
# NEDAP Ground Station (NGS) · station/run_tests.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Runs the tests of every station program (each folder here with a tests/ folder), each in its own Python process
so no program sees another's modules. Exits with 1 if any fail.

  python3 station/run_tests.py            all programs
  python3 station/run_tests.py passes     one or more by folder name

Some tests compare against reference programs (python-sgp4, Skyfield) and are skipped, with a note, when those are
not installed.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def programs():
    return sorted(d for d in os.listdir(HERE) if os.path.isdir(os.path.join(HERE, d, 'tests')))


def main(argv):
    names = argv or programs()
    failed = []
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    for name in names:
        print(f'== {name}', flush=True)
        r = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'],
                           cwd=os.path.join(HERE, name), env=env, capture_output=True, text=True)
        lines = r.stderr.strip().splitlines()
        print('\n'.join(lines[-3:]) if r.returncode == 0 else r.stderr, flush=True)
        if r.returncode:
            failed.append(name)
    print('\nAll passed.' if not failed else f'\nFAILED: {", ".join(failed)}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
