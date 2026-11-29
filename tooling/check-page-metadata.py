"""Require descriptive metadata on public bilingual documentation pages."""
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
errors = []
pages = sorted([*root.glob('en/**/*.mdx'), *root.glob('zh-CN/**/*.mdx')])
for page in pages:
    text = page.read_text()
    front = re.match(r'\A---\s*\n(.*?)\n---(?:\s*\n|$)', text, re.S)
    if not front:
        errors.append(f'{page.relative_to(root)}: missing front matter')
        continue
    for field in ('title', 'description'):
        value = re.search(rf'^{field}:[ \t]*([^\n]*)$', front[1], re.M)
        if not value or not value[1].strip().strip('"\'').strip():
            errors.append(f'{page.relative_to(root)}: missing {field}')
if not pages:
    errors.append('No documentation pages found')
if errors:
    raise SystemExit('\n'.join(errors))
print(f'Validated title and description on {len(pages)} documentation pages')
