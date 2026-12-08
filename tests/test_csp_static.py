"""The station's Content-Security-Policy allows only same-origin files: no inline <style>, style="" or inline <script>.
A page that breaks this loses its layout or its code in a real browser (the browser tests bypass CSP to fake a mic).
Every stylesheet and script a page links must also be on the server's list of files it serves.
Run: python tests/test_csp_static.py
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = sorted((ROOT / 'prototype').glob('*.html'))


class CspStatic(unittest.TestCase):
    def test_no_inline_styles_or_scripts(self):
        for page in PAGES:
            html = page.read_text(encoding='utf-8')
            self.assertNotIn('<style', html, page.name)
            self.assertIsNone(re.search(r'\sstyle=', html), page.name)
            for tag in re.findall(r'<script\b[^>]*>', html):
                self.assertIn('src=', tag, f'{page.name}: inline script {tag}')

    def test_linked_files_are_served(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        for page in PAGES:
            html = page.read_text(encoding='utf-8')
            for ref in re.findall(r'(?:href|src)="([^":#?]+\.(?:css|js))"', html):
                self.assertIn(f"'/{ref}'", server, f'{page.name} links {ref}, which the server does not serve')


if __name__ == '__main__':
    unittest.main()
