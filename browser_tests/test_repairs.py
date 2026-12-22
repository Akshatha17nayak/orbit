from pathlib import Path
import shutil

from engine.pipeline import scan_project
from engine.policy import route
from engine.models import Bug


ROOT = Path(__file__).resolve().parents[1]


def check_result(project, report, source, old, new):
    assert report["summary"]["browser_verified"] == 1, report["bugs"]
    assert report["summary"]["calls"] == 0
    finding = Bug(**report["bugs"][0])
    assert finding.attempts == 2 and "twice" in finding.verify_reason
    assert finding.category == "BrowserFailure" and finding.method == "rule"
    assert finding.file == source and route(finding) == "approval"
    assert old in finding.diff and new in finding.diff
    assert old in (project / source).read_text()
    assert not (project / ".junit.xml").exists()


def test_dom_repair():
    project = ROOT / "examples/browser_cart"
    check_result(project, scan_project(str(project), frontend=True),
                 "src/cart.js", "getElementByID", "getElementById")


def test_react_repair(tmp_path):
    tools = ROOT / "browser_tests/react-tools/node_modules"
    (tmp_path / "tests").mkdir()
    (tmp_path / "src").mkdir()
    for source in ("react/umd/react.development.js", "react-dom/umd/react-dom.development.js",
                   "@babel/standalone/babel.min.js"):
        shutil.copy(tools / source, tmp_path)
    (tmp_path / "src/Counter.jsx").write_text("""function Counter() {
  const [count, setCount] = React.useState(0);
  return <button onclick={() => setCount(count + 1)}>Count {count}</button>;
}
ReactDOM.createRoot(document.getElementById('app')).render(<Counter />);
""")
    (tmp_path / "tests/test_browser.py").write_text("""
from pathlib import Path
from playwright.sync_api import sync_playwright

def test_counter(record_property):
    record_property('securefix_source', 'src/Counter.jsx')
    with sync_playwright() as pw:
        chrome = 'chrome' if Path('/Applications/Google Chrome.app').exists() else None
        with pw.chromium.launch(channel=chrome) as browser:
            page = browser.new_page()
            page.set_content('<div id="app"></div>')
            for name in ('react.development.js', 'react-dom.development.js', 'babel.min.js'):
                page.add_script_tag(path=name)
            script = page.evaluate("src => Babel.transform(src, {presets: ['react']}).code",
                                   Path('src/Counter.jsx').read_text())
            page.add_script_tag(content=script)
            page.get_by_role('button', name='Count 0').click(timeout=3000)
            assert page.get_by_role('button').inner_text() == 'Count 1'
""")
    check_result(tmp_path, scan_project(str(tmp_path), frontend=True),
                 "src/Counter.jsx", "onclick", "onClick")
