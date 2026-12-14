"""Count custom properties referenced against defined, out of the committed sheet."""
import re
import subprocess

REPO = '/home/sandbox/pipe-orchestrator'


def count(ref: str):
    css = subprocess.run(['git', '-C', REPO, 'cat-file', '-p', f'{ref}:design/app.css'],
                         capture_output=True, text=True).stdout
    referenced = set(re.findall(r'var\((--[a-z0-9-]+)\)', css))
    defined = set(re.findall(r'^\s*(--[a-z0-9-]+)\s*:', css, re.MULTILINE))
    undefined = sorted(referenced - defined)
    colours = [name for name in undefined if name.startswith('--colors-') or name in {
        '--focus-ring'} or not name.startswith(('--space-', '--type-', '--radius-'))]
    print(ref, 'bytes', len(css), '| referenced', len(referenced), '| defined', len(defined),
          '| undefined', len(undefined), '| of which look like colours', len(colours))
    print('   undefined:', ', '.join(undefined) if undefined else 'none')
    return referenced, defined, undefined


count('4d12cb5')
count('HEAD')
