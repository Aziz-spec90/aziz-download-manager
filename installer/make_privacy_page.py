"""Render PRIVACY.md as docs/privacy.html (the page the Chrome Web Store listing links to)."""
from pathlib import Path
import markdown

root = Path(__file__).resolve().parent.parent
body = markdown.markdown((root / "PRIVACY.md").read_text(encoding="utf-8"), extensions=["tables"])
page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Privacy policy: Aziz Download Manager</title><link rel="icon" href="icon.png">
<link href="https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible:wght@400;700&family=Bricolage+Grotesque:opsz,wght@12..96,700&display=swap" rel="stylesheet">
<style>
 body {{ margin:0; background:#EEF2F8; color:#0E1A33; font:400 1.0625rem/1.65 "Atkinson Hyperlegible","Segoe UI",sans-serif; }}
 main {{ max-width: 46em; margin: 0 auto; padding: 32px 24px 80px; }}
 a {{ color:#1B4FC4; }} a:focus-visible {{ outline:3px solid #2563EB; outline-offset:3px; }}
 h1, h2 {{ font-family:"Bricolage Grotesque","Segoe UI",sans-serif; letter-spacing:-0.02em; line-height:1.15; }}
 h1 {{ font-size: 2.4rem; margin: 28px 0 8px; }} h2 {{ font-size: 1.45rem; margin-top: 40px; }}
 table {{ border-collapse: collapse; width: 100%; background:#fff; border-radius: 12px; overflow:hidden; font-size: .97rem; }}
 th, td {{ text-align:left; padding: 10px 14px; border-bottom: 1px solid #E3E9F3; vertical-align: top; }}
 th {{ background:#DCE4F2; }} code {{ background:#fff; padding:1px 6px; border-radius:5px; }}
 .back {{ font-weight:700; text-decoration:none; }}
</style></head>
<body><main><a class="back" href="index.html">Aziz Download Manager</a>
{body}
</main></body></html>
"""
(root / "docs" / "privacy.html").write_text(page, encoding="utf-8")
print("docs/privacy.html written")
