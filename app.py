import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
import uvicorn

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploaded_scripts"
UPLOAD_DIR.mkdir(exist_ok=True)
DEVICE_STORE = BASE_DIR / "devices.json"
REQ_FILE = BASE_DIR / "requirements.txt"

REQUIRED_PACKAGES = ["fastapi", "uvicorn", "python-multipart"]


def ensure_dependencies() -> str:
    """Install required packages automatically so manual pip commands aren't needed."""
    if not REQ_FILE.exists():
        REQ_FILE.write_text("\n".join(REQUIRED_PACKAGES) + "\n", encoding="utf-8")

    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", str(REQ_FILE)],
        )
        return "Dependencies ready"
    except Exception as e:
        return f"Auto-install notice: {e}"


DEP_STATUS = ensure_dependencies()

app = FastAPI(title="Mobile Script Runner")

RUNNER: Dict[str, Any] = {
    "proc": None,
    "file": None,
    "status": "stopped",
}


def load_devices() -> Dict[str, Any]:
    if DEVICE_STORE.exists():
        try:
            return json.loads(DEVICE_STORE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_devices(data: Dict[str, Any]) -> None:
    DEVICE_STORE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_or_register_device(request: Request, device_id: str | None) -> tuple[str, Dict[str, Any]]:
    devices = load_devices()
    did = (device_id or "").strip()
    if not did:
        did = f"dev_{uuid.uuid4().hex[:10]}"

    ua = request.headers.get("user-agent", "Unknown Device")[:90]
    info = devices.get(did, {})
    info["user_agent"] = ua
    info.setdefault("selected_file", "")
    devices[did] = info
    save_devices(devices)
    return did, info


def get_script_files() -> list[str]:
    return sorted([p.name for p in UPLOAD_DIR.glob("*.py") if p.is_file()])


def is_running() -> bool:
    proc = RUNNER.get("proc")
    return proc is not None and proc.poll() is None


def stop_running_process() -> None:
    if is_running():
        proc = RUNNER["proc"]
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    RUNNER["proc"] = None
    RUNNER["status"] = "stopped"


def render_page(body: str) -> HTMLResponse:
    return HTMLResponse(
        f"""
        <!DOCTYPE html>
        <html lang="en">
        <head>
          <meta charset="UTF-8" />
          <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
          <title>Script Runner</title>
          <style>
            * {{
              box-sizing: border-box;
            }}
            body {{
              margin: 0;
              padding: 12px;
              background: #090d16;
              color: #f8fafc;
              font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
              min-height: 100vh;
            }}
            .mobile-wrap {{
              width: 100%;
              max-width: 430px;
              margin: 0 auto;
              background: #131b2e;
              border: 1px solid #26334d;
              border-radius: 16px;
              padding: 16px;
            }}
            .header {{
              display: flex;
              align-items: center;
              justify-content: space-between;
              gap: 8px;
              margin-bottom: 12px;
            }}
            .header h2 {{
              margin: 0;
              font-size: 18px;
            }}
            .pill {{
              font-size: 11px;
              padding: 4px 8px;
              border-radius: 999px;
              background: #1e293b;
              border: 1px solid #334155;
              color: #93c5fd;
              white-space: nowrap;
            }}
            .section {{
              background: #0c1220;
              border: 1px solid #1e293b;
              border-radius: 12px;
              padding: 12px;
              margin-top: 12px;
            }}
            .section-title {{
              font-size: 14px;
              font-weight: 700;
              margin: 0 0 10px;
              color: #e2e8f0;
            }}
            .meta {{
              font-size: 12px;
              color: #94a3b8;
              line-height: 1.45;
              word-break: break-word;
            }}
            .notice {{
              background: rgba(37, 99, 235, 0.16);
              border: 1px solid #3b82f6;
              color: #bfdbfe;
              padding: 10px 12px;
              border-radius: 10px;
              font-size: 13px;
              margin-bottom: 10px;
            }}
            .run-badge {{
              background: rgba(22, 163, 74, 0.16);
              border: 1px solid #22c55e;
              color: #86efac;
              padding: 10px 12px;
              border-radius: 10px;
              font-size: 13px;
              margin-bottom: 10px;
            }}
            input[type="file"], select {{
              width: 100%;
              padding: 10px;
              border-radius: 10px;
              border: 1px solid #334155;
              background: #131b2e;
              color: #f8fafc;
              font-size: 14px;
              margin-bottom: 10px;
            }}
            button {{
              width: 100%;
              padding: 12px;
              border: none;
              border-radius: 10px;
              font-size: 14px;
              font-weight: 700;
              color: #ffffff;
              background: #2563eb;
              cursor: pointer;
            }}
            button.start {{
              background: #16a34a;
            }}
            button.stop {{
              background: #dc2626;
              margin-top: 8px;
            }}
          </style>
        </head>
        <body>
          <div class="mobile-wrap">
            {body}
          </div>
          <script>
            (function() {{
              const KEY = "runner_device_id";
              let did = localStorage.getItem(KEY);
              if (!did) {{
                did = "dev_" + Math.random().toString(36).slice(2, 12);
                localStorage.setItem(KEY, did);
              }}
              document.querySelectorAll("form[data-device-form='1']").forEach((form) => {{
                let inp = form.querySelector("input[name='device_id']");
                if (!inp) {{
                  inp = document.createElement("input");
                  inp.type = "hidden";
                  inp.name = "device_id";
                  form.appendChild(inp);
                }}
                inp.value = did;
              }});
              const url = new URL(window.location.href);
              if (!url.searchParams.get("device_id") && did) {{
                url.searchParams.set("device_id", did);
                window.history.replaceState({{}}, "", url.toString());
              }}
            }})();
          </script>
        </body>
        </html>
        """
    )


@app.get("/", response_class=HTMLResponse)
async def home(request: Request, device_id: str = "", notice: str = ""):
    did, dev_info = get_or_register_device(request, device_id)
    files = get_script_files()
    running = is_running()

    selected = (
        dev_info.get("selected_file")
        or RUNNER.get("file")
        or (files[0] if files else "")
    )

    notice_html = f'<div class="notice">{notice}</div>' if notice else ""

    if running:
        status_html = (
            f'<div class="run-badge">Running: <b>{RUNNER.get("file")}</b></div>'
            '<form method="post" action="/stop" data-device-form="1">'
            f'<input type="hidden" name="device_id" value="{did}" />'
            '<button type="submit" class="stop">Stop</button>'
            "</form>"
        )
    else:
        status_html = '<div class="meta">Status: Stopped</div>'

    if files:
        options_html = "".join(
            f'<option value="{f}" {"selected" if f == selected else ""}>{f}</option>'
            for f in files
        )
        run_block = f"""
          <form method="post" action="/start" data-device-form="1">
            <input type="hidden" name="device_id" value="{did}" />
            <select name="script_file">{options_html}</select>
            <button type="submit" class="start">Start</button>
          </form>
        """
    else:
        run_block = '<div class="meta">No .py file uploaded yet.</div>'

    body = f"""
      <div class="header">
        <h2>Script Runner</h2>
        <span class="pill">Mobile View</span>
      </div>

      {notice_html}

      <div class="section">
        <div class="section-title">Device Saved</div>
        <div class="meta">
          <b>Device ID:</b> {did}<br />
          <b>Saved File:</b> {selected or "None"}<br />
          <b>Setup:</b> {DEP_STATUS}
        </div>
      </div>

      <div class="section">
        <div class="section-title">Upload .py File</div>
        <form method="post" action="/upload" enctype="multipart/form-data" data-device-form="1">
          <input type="hidden" name="device_id" value="{did}" />
          <input type="file" name="file" accept=".py" required />
          <button type="submit">Upload</button>
        </form>
      </div>

      <div class="section">
        <div class="section-title">Select &amp; Start</div>
        {status_html}
        {run_block}
      </div>
    """
    return render_page(body)


@app.post("/upload")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    device_id: str = Form(""),
):
    did, dev_info = get_or_register_device(request, device_id)
    safe_name = Path(file.filename or "").name
    if not safe_name.endswith(".py"):
        return RedirectResponse(url=f"/?device_id={did}&notice=Only+.py+files+allowed", status_code=303)

    dest = (UPLOAD_DIR / safe_name).resolve()
    if dest.parent != UPLOAD_DIR.resolve():
        return RedirectResponse(url=f"/?device_id={did}&notice=Invalid+file+name", status_code=303)

    content = await file.read()
    dest.write_bytes(content)

    devices = load_devices()
    devices[did]["selected_file"] = safe_name
    save_devices(devices)

    return RedirectResponse(url=f"/?device_id={did}&notice=Uploaded+{safe_name}", status_code=303)


@app.post("/start")
async def start_script(
    request: Request,
    script_file: str = Form(...),
    device_id: str = Form(""),
):
    did, _ = get_or_register_device(request, device_id)
    safe_name = Path(script_file).name
    target = (UPLOAD_DIR / safe_name).resolve()
    if not target.exists() or target.parent != UPLOAD_DIR.resolve():
        return RedirectResponse(url=f"/?device_id={did}&notice=File+not+found", status_code=303)

    devices = load_devices()
    devices[did]["selected_file"] = safe_name
    save_devices(devices)

    stop_running_process()
    proc = subprocess.Popen(
        [sys.executable, str(target)],
        cwd=str(UPLOAD_DIR),
    )
    RUNNER["proc"] = proc
    RUNNER["file"] = safe_name
    RUNNER["status"] = "running"

    return RedirectResponse(url=f"/?device_id={did}&notice=Started+{safe_name}", status_code=303)


@app.post("/stop")
async def stop_script(request: Request, device_id: str = Form("")):
    did, _ = get_or_register_device(request, device_id)
    stop_running_process()
    return RedirectResponse(url=f"/?device_id={did}&notice=Stopped", status_code=303)


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
