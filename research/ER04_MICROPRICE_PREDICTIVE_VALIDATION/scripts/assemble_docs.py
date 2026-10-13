"""Splice generated table sections (outputs/TABLES.md) into *.src.md templates -> final markdown (presentation only).

Usage: python -X utf8 -B -s assemble_docs.py
"""
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent


def sections(text):
    out, key = {}, None
    for line in text.splitlines():
        if line.startswith('### '):
            key = line[4:]
            out[key] = [line]
        elif key is not None:
            out[key].append(line)
    return {k: '\n'.join(v).strip() for k, v in out.items()}


def main():
    secs = sections((PACKAGE / 'outputs' / 'TABLES.md').read_text(encoding='utf-8'))
    for src in sorted(PACKAGE.glob('*.src.md')):
        text = src.read_text(encoding='utf-8')

        def repl(m):
            matches = [v for k, v in secs.items() if k.startswith(m.group(1))]
            if len(matches) != 1:
                raise KeyError(m.group(1))
            return matches[0]

        out = re.sub(r'\{\{([^}]+)\}\}', repl, text)
        dest = src.with_name(src.name.replace('.src.md', '.md'))
        dest.write_text(out, encoding='utf-8')
        print(dest.name, len(out))


if __name__ == '__main__':
    main()
