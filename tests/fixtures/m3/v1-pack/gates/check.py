"""Small local tool; writes real JSON diagnostics for a toy workspace."""
import json
import sys
from pathlib import Path

scope, = sys.argv[1:]
source, export = 'app.json', 'health'
finding = None
if scope == 'contract' and export not in json.loads(Path(source).read_text()).get('exports', []):
    finding = ('export-missing', source, 'Required contract export is absent')
elif scope == 'readme' and not Path('README.md').read_text().strip():
    finding = ('readme-missing', 'README.md', 'Pack instructions are empty')
elif scope == 'config' and json.loads(Path('config.json').read_text()).get('enabled') is not True:
    finding = ('config-invalid', 'config.json', 'Required setting is disabled')
print(json.dumps({'findings': [] if finding is None else [dict(zip(
    ('rule_id', 'location', 'message', 'severity'), (*finding, 'error'), strict=True))]}))
raise SystemExit(int(finding is not None))
