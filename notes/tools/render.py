"""Render the mermaid blocks of a note to PNG. Usage (Python with playwright): python tools/render.py handbook
Writes <name>.built.md with the diagrams replaced by pictures."""
import pathlib, re, sys
from playwright.sync_api import sync_playwright

NOTES = pathlib.Path(__file__).resolve().parent.parent
FIGS = NOTES / "figures"
FIGS.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    page = browser.new_page(viewport={"width": 700, "height": 900}, device_scale_factor=2)
    for name in sys.argv[1:]:
        count = 0
        def draw(match):
            global count
            count += 1
            page.set_content('<body style="margin:0"><div id="d" style="display:inline-block;padding:6px;background:#fff"></div></body>')
            page.add_script_tag(path=str(NOTES / "tools" / "mermaid.min.js"))
            page.evaluate("""async code => {
                mermaid.initialize({startOnLoad: false, theme: 'base', themeVariables: {
                    primaryColor: '#e0e9fd', primaryBorderColor: '#1d4ed8', primaryTextColor: '#111827',
                    lineColor: '#4b5563', secondaryColor: '#dcfce7', tertiaryColor: '#f8fafc',
                    fontFamily: 'Segoe UI', fontSize: '14px'}});
                const d = document.getElementById('d');
                d.innerHTML = (await mermaid.render('g', code)).svg;
                const svg = d.querySelector('svg'), box = svg.viewBox.baseVal;
                const scale = Math.min(1, 688 / box.width, 620 / box.height);
                svg.style.maxWidth = 'none';
                svg.setAttribute('width', box.width * scale);
                svg.setAttribute('height', box.height * scale);
            }""", match[1])
            file = f"{name}_{count:02}.png"
            page.locator("#d").screenshot(path=str(FIGS / file))
            return f"![Diagram](figures/{file})"
        text = (NOTES / f"{name}.md").read_text(encoding="utf-8")
        built = re.sub(r"^```mermaid\n(.*?)^```$", draw, text, flags=re.M | re.S)
        (NOTES / f"{name}.built.md").write_text(built, encoding="utf-8")
        print(name, count, "diagrams")
    browser.close()
