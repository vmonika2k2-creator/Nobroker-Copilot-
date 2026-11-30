"""One-time installer. Run from the repo root (the folder that contains app.py):
    python nobroker_copilot/install.py
Adds 4 lines to app.py (backup: app.py.bak) so the floating "Need Help? Ask Copilot" button opens the new copilot."""
import pathlib, re, shutil, sys
root = pathlib.Path(__file__).resolve().parent.parent
app = root / "app.py"
if not app.exists(): sys.exit("app.py not found. Run this from the repo root: python nobroker_copilot/install.py")
src = app.read_text(encoding="utf-8"); MARK = "# --- NoBroker Copilot v2 ---"
if MARK in src: sys.exit("Already installed. Restart: python app.py")
m = re.search(r"^app = Flask\(.*\)[ \t]*$", src, re.M)
if not m: sys.exit("Could not find the 'app = Flask(...)' line. Add the 4 lines from nobroker_copilot/README.md by hand.")
block = f"""
{MARK}
import sys as _sys; _sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "nobroker_copilot"))
from backend.flask_bp import bp as _copilot_v2_bp
app.register_blueprint(_copilot_v2_bp)   # must come before the old /copilot route
# --- end ---
"""
shutil.copy(app, root / "app.py.bak"); app.write_text(src[:m.end()] + block + src[m.end():], encoding="utf-8")
print("Done. Backup saved as app.py.bak.\nRestart:  python app.py   then open http://127.0.0.1:5000 and click 'Need Help? Ask Copilot'.")
