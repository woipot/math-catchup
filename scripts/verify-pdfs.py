"""Ensure Linux output retains the accepted page count of every teaching PDF."""
import hashlib
import json
from pathlib import Path
import pypdfium2 as pdfium

expected=json.loads(Path('docker/pdf/expected-pages.json').read_text())
for name,count in expected.items():
    with pdfium.PdfDocument(name) as pdf:
        if len(pdf)!=count: raise ValueError(f'{name}: expected {count} pages, got {len(pdf)}')
print(f'Page parity: {len(expected)} PDF, {sum(expected.values())} pages, no differences')
