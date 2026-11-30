"""Docker entry point; the engines retain their fail-closed content/layout audits."""
import argparse
import subprocess
import sys

parser = argparse.ArgumentParser()
parser.add_argument('target', choices=['all', 'week', 'plan', 'diagnostics'])
parser.add_argument('number', nargs='?', type=int, choices=range(1, 5))
args = parser.parse_args()
if args.target == 'week' and args.number is None:
    parser.error('week requires a number 1–4')
commands = []
if args.target == 'all':
    commands.append(['_src/december/build.py', '--all'])
if args.target == 'week':
    commands.append(['_src/december/build.py', '--week', str(args.number)])
if args.target in ('all', 'plan'):
    commands.append(['_src/build_year_plan.py', '--render'])
if args.target in ('all', 'diagnostics'):
    commands.append(['_src/build_diagnostic.py', '--render'])
for command in commands:
    subprocess.run([sys.executable, *command], check=True)

if args.target == 'week':
    from pathlib import Path
    sys.path.insert(0, str(Path('_src/december').resolve()))
    import build
    build.build_days(build.load_config(Path(f'_src/december/data/week{args.number}.py')))
if args.target == 'all':
    subprocess.run([sys.executable, 'scripts/verify-pdfs.py'], check=True)
