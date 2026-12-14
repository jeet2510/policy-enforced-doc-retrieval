import os
import re
import string
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

# Configuration
BATCH_SIZE = 60
DOWNLOAD_FOLDER = os.path.join(os.getcwd(), "downloaded_pdfs")
os.makedirs(DOWNLOAD_FOLDER, exist_ok=True)

HTML_UI = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>URL Parameter Iterator & PDF Downloader</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f3f6fb; color: #1e293b; margin: 0; padding: 30px; }
        .container { max-width: 900px; margin: auto; background: #ffffff; padding: 25px; border-radius: 10px; box-shadow: 0 4px 16px rgba(15,23,42,0.08); border: 1px solid #dbe3ef; }
        h1 { margin-top: 0; font-size: 22px; color: #0369a1; }
        .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 15px; margin-bottom: 15px; }
        .full { grid-column: span 2; }
        label { display: block; font-size: 13px; margin-bottom: 5px; color: #475569; font-weight: 600; }
        input { width: 100%; padding: 10px; border-radius: 6px; border: 1px solid #cbd5e1; background: #ffffff; color: #172033; box-sizing: border-box; font-family: monospace; }
        input:focus { outline: 2px solid #bae6fd; border-color: #0284c7; }
        button { background: #0284c7; color: white; border: none; padding: 12px 20px; border-radius: 6px; font-weight: bold; cursor: pointer; font-size: 14px; }
        button:hover { background: #0369a1; }
        button:disabled { background: #94a3b8; cursor: not-allowed; }
        .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 15px; margin-top: 25px; }
        .card { background: #f8fafc; padding: 15px; border-radius: 8px; border: 1px solid #dbe3ef; text-align: center; }
        .card h2 { margin: 5px 0 0; font-size: 28px; color: #0369a1; }
        .card span { font-size: 12px; color: #475569; text-transform: uppercase; }
        #log { margin-top: 20px; background: #f8fafc; color: #1e293b; padding: 15px; border-radius: 8px; height: 300px; overflow-y: auto; font-family: monospace; font-size: 12px; line-height: 1.5; border: 1px solid #cbd5e1; }
        .log-hit { color: #15803d; }
        .log-dl { color: #0369a1; font-weight: bold; }
        .log-err { color: #b91c1c; }

        @media print {
            body { background: #ffffff; color: #000000; padding: 0; }
            .container { max-width: none; box-shadow: none; border: 0; padding: 0; }
            button { display: none; }
            input, .card, #log { background: #ffffff; color: #000000; border-color: #999999; }
            h1, .card h2, .log-hit, .log-dl, .log-err { color: #000000; }
        }
    </style>
</head>
<body>
<div class="container">
    <h1>URL Parameter Iterator & Kiosk PDF Downloader</h1>
    <div class="grid">
        <div class="full">
            <label>Base Target URL (up to ?f=)</label>
            <input type="text" id="baseUrl" placeholder="https://example.com/view.aspx?f=" value="https://example.com/view.aspx?f=">
        </div>
        <div>
            <label>Starting String (7 chars, a–z)</label>
            <input type="text" id="startStr" value="lyxztxe" maxlength="10">
        </div>
        <div>
            <label>Iterations (1 iteration = 60 concurrent requests)</label>
            <input type="number" id="iterations" value="1" min="1" max="1000">
        </div>
        <div class="full">
            <label>Optional Session Cookie (if endpoint requires auth)</label>
            <input type="text" id="cookie" placeholder="ASP.NET_SessionId=...">
        </div>
    </div>
    <button id="startBtn" onclick="startProcess()">Start Batch Execution</button>

    <div class="stats">
        <div class="card"><span>Requests Sent</span><h2 id="statSent">0</h2></div>
        <div class="card"><span>PDF MIME Matches</span><h2 id="statValid">0</h2></div>
        <div class="card"><span>Documents Downloaded</span><h2 id="statDownloaded">0</h2></div>
    </div>

    <div id="log">Ready. Saving files to: <strong>{{ folder }}</strong><br></div>
</div>

<script>
function logMsg(msg, cls = "") {
    const log = document.getElementById("log");
    log.innerHTML += `<div class="${cls}">${msg}</div>`;
    log.scrollTop = log.scrollHeight;
}

async function startProcess() {
    const btn = document.getElementById("startBtn");
    const baseUrl = document.getElementById("baseUrl").value.trim();
    const startStr = document.getElementById("startStr").value.trim().toLowerCase();
    const iterations = parseInt(document.getElementById("iterations").value, 10);
    const cookie = document.getElementById("cookie").value.trim();

    if (!baseUrl || !startStr || isNaN(iterations) || iterations < 1) {
        alert("Please fill in a valid URL, starting string, and iteration count.");
        return;
    }

    btn.disabled = true;
    let totalSent = 0, totalValid = 0, totalDownloaded = 0;
    document.getElementById("statSent").innerText = "0";
    document.getElementById("statValid").innerText = "0";
    document.getElementById("statDownloaded").innerText = "0";

    logMsg(`Starting ${iterations} iteration(s) (${iterations * 60} total combinations) from "${startStr}"...`);

    for (let i = 0; i < iterations; i++) {
        logMsg(`--- Running Iteration ${i + 1} of ${iterations} (60 requests) ---`);
        try {
            const res = await fetch("/run-batch", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    base_url: baseUrl,
                    start_str: startStr,
                    batch_index: i,
                    cookie: cookie
                })
            });
            const data = await res.json();
            if (data.error) {
                logMsg(`Error: ${data.error}`, "log-err");
                break;
            }

            totalSent += data.sent;
            totalValid += data.valid_responses;
            totalDownloaded += data.downloaded;

            document.getElementById("statSent").innerText = totalSent;
            document.getElementById("statValid").innerText = totalValid;
            document.getElementById("statDownloaded").innerText = totalDownloaded;

            data.logs.forEach(item => {
                logMsg(item.msg, item.type);
            });
        } catch (err) {
            logMsg(`Batch ${i + 1} failed: ${err}`, "log-err");
            break;
        }
    }

    logMsg(`<strong>Completed!</strong> Sent: ${totalSent} | PDF MIME Matches: ${totalValid} | Downloaded: ${totalDownloaded}`, "log-hit");
    btn.disabled = false;
}
</script>
</body>
</html>
"""

def str_to_int(s):
    """Convert base-26 lowercase string (a=0..z=25) to integer."""
    num = 0
    for ch in s:
        num = num * 26 + (ord(ch) - ord('a'))
    return num

def int_to_str(num, length):
    """Convert integer back to base-26 lowercase string of fixed length."""
    chars = []
    for _ in range(length):
        chars.append(chr(ord('a') + (num % 26)))
        num //= 26
    return "".join(reversed(chars))

def is_pdf_response(resp):
    """Check MIME type (Content-Type) and PDF magic header."""
    mime_type = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
    has_pdf_mime = mime_type == "application/pdf"
    has_pdf_magic = resp.content.startswith(b"%PDF-") or resp.content[:4] == b"%PDF"
    return has_pdf_mime or has_pdf_magic, mime_type

def extract_and_download_pdf(session, page_url, html_text, code):
    """
    Handles ASP.NET kiosk viewer pages containing <embed>, <iframe>,
    <object>, <a>, or script references, verifying PDF MIME type before saving.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    pdf_url = None

    for tag in soup.find_all(["iframe", "embed", "object", "a"]):
        src = tag.get("src") or tag.get("data") or tag.get("href")
        if src and (".pdf" in src.lower() or "download" in src.lower() or "handler" in src.lower() or "ashx" in src.lower()):
            pdf_url = urljoin(page_url, src)
            break

    if not pdf_url:
        match = re.search(r'["\']([^"\']+\.(?:pdf|ashx)[^"\']*)["\']', html_text, re.IGNORECASE)
        if match:
            pdf_url = urljoin(page_url, match.group(1))

    if not pdf_url:
        return False, None, None

    r_pdf = session.get(pdf_url, timeout=15)
    is_pdf, mime_type = is_pdf_response(r_pdf)
    if r_pdf.status_code == 200 and is_pdf and len(r_pdf.content) > 0:
        filename = os.path.join(DOWNLOAD_FOLDER, f"{code}.pdf")
        with open(filename, "wb") as f:
            f.write(r_pdf.content)
        return True, filename, mime_type

    return False, None, mime_type

def process_single_code(base_url, code, cookie_header):
    url = f"{base_url}{code}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
    }
    if cookie_header:
        headers["Cookie"] = cookie_header

    session = requests.Session()
    session.headers.update(headers)

    try:
        resp = session.get(url, timeout=15)
        content_len = len(resp.content)
        is_pdf, mime_type = is_pdf_response(resp)

        # Case A: Direct PDF response identified by MIME type / PDF header
        if is_pdf and content_len > 0:
            filename = os.path.join(DOWNLOAD_FOLDER, f"{code}.pdf")
            with open(filename, "wb") as f:
                f.write(resp.content)
            return {
                "status": "downloaded",
                "code": code,
                "len": content_len,
                "mime": mime_type or "application/pdf",
                "file": filename
            }

        # Case B: Non-PDF response (e.g., text/html viewer or form shell); check for embedded PDF link
        if "text/html" in mime_type or "application/xhtml+xml" in mime_type:
            downloaded, filename, sub_mime = extract_and_download_pdf(session, url, resp.text, code)
            if downloaded:
                return {
                    "status": "downloaded",
                    "code": code,
                    "len": content_len,
                    "mime": sub_mime or "application/pdf",
                    "file": filename
                }

        return {
            "status": "non_pdf",
            "code": code,
            "len": content_len,
            "mime": mime_type or "unknown"
        }

    except Exception as e:
        return {"status": "error", "code": code, "error": str(e)}

@app.route("/")
def index():
    return render_template_string(HTML_UI, folder=DOWNLOAD_FOLDER)

@app.route("/run-batch", methods=["POST"])
def run_batch():
    data = request.json
    base_url = data.get("base_url", "")
    start_str = data.get("start_str", "lyxztxe")
    batch_index = int(data.get("batch_index", 0))
    cookie = data.get("cookie", "")

    if not all(c in string.ascii_lowercase for c in start_str):
        return jsonify({"error": "Starting string must only contain lowercase letters a-z."}), 400

    length = len(start_str)
    max_val = 26 ** length
    start_num = str_to_int(start_str) + (batch_index * BATCH_SIZE)

    codes = [int_to_str((start_num + offset) % max_val, length) for offset in range(BATCH_SIZE)]

    sent = len(codes)
    valid_responses = 0
    downloaded = 0
    logs = []

    with ThreadPoolExecutor(max_workers=BATCH_SIZE) as executor:
        futures = {executor.submit(process_single_code, base_url, c, cookie): c for c in codes}
        for future in as_completed(futures):
            res = future.result()
            if res["status"] == "downloaded":
                valid_responses += 1
                downloaded += 1
                logs.append({
                    "type": "log-dl",
                    "msg": f"[DOWNLOADED] f={res['code']} ({res['len']} bytes, MIME: {res['mime']}) -> Saved as {res['code']}.pdf"
                })
            elif res["status"] == "non_pdf":
                logs.append({
                    "type": "log-hit",
                    "msg": f"[NON-PDF] f={res['code']} ({res['len']} bytes, MIME: {res['mime']})"
                })
            elif res["status"] == "error":
                logs.append({
                    "type": "log-err",
                    "msg": f"[ERROR] f={res['code']} -> {res['error']}"
                })

    return jsonify({
        "sent": sent,
        "valid_responses": valid_responses,
        "downloaded": downloaded,
        "logs": logs
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)