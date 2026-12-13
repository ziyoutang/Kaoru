"""Serve the Kaoru preview and its optional OpenAI writing endpoint on localhost."""

import argparse
import json
import os
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


HOST, PORT = "127.0.0.1", 4173
PREVIEW_URL = f"http://{HOST}:{PORT}"
ASSISTANT_PATH = "/api/writing-assistant"
ALLOWED_HOSTS = {f"{HOST}:{PORT}", f"localhost:{PORT}"}
TASKS = {
    "poem": "Write a short original poem from the supplied text or prompt. Ground it in specific sensory details. Return only the poem, with its line breaks.",
    "polish": "Polish the supplied writing for clarity and rhythm. Preserve the author's voice, meaning, language, and any poem line breaks. Return only the revised text.",
}


def get_suggestion(task, source, api_key):
    payload = {
        "model": os.environ.get("OPENAI_MODEL") or "gpt-6-luna",
        "instructions": TASKS[task],
        "input": source,
        "store": False,
        "max_output_tokens": 1200,
    }
    request = Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    return "\n".join(
        part["text"]
        for item in result.get("output", [])
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text"
    ).strip()


class PreviewHandler(SimpleHTTPRequestHandler):
    def send_json(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != ASSISTANT_PATH:
            return super().do_GET()
        if self.headers.get("Host") not in ALLOWED_HOSTS:
            return self.send_json(HTTPStatus.FORBIDDEN, {"error": "Open the Kaoru preview on localhost."})
        self.send_json(HTTPStatus.OK, {"configured": bool(os.environ.get("OPENAI_API_KEY", "").strip())})

    def do_POST(self):
        if self.path != ASSISTANT_PATH:
            return self.send_json(HTTPStatus.NOT_FOUND, {"error": "This page does not accept writing requests."})
        host = self.headers.get("Host")
        if host not in ALLOWED_HOSTS or self.headers.get("Origin") != f"http://{host}":
            return self.send_json(HTTPStatus.FORBIDDEN, {"error": "Send writing requests from the local Kaoru preview."})
        api_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not api_key:
            return self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Set OPENAI_API_KEY and restart the local preview."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16000 or self.headers.get_content_type() != "application/json":
                raise ValueError
            payload = json.loads(self.rfile.read(size))
            task, source = payload["task"], payload["source"]
            if task not in TASKS or not isinstance(source, str) or not 0 < len(source.strip()) <= 2400:
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Choose a writing task and enter up to 2,400 characters."})
        try:
            suggestion = get_suggestion(task, source.strip(), api_key)
        except (OSError, URLError, ValueError, KeyError):
            return self.send_json(HTTPStatus.BAD_GATEWAY, {"error": "OpenAI could not answer. Check the API key and connection, then try again."})
        if not suggestion:
            return self.send_json(HTTPStatus.BAD_GATEWAY, {"error": "OpenAI did not return a suggestion. Try a shorter prompt."})
        self.send_json(HTTPStatus.OK, {"text": suggestion})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="Open the preview in your browser.")
    args = parser.parse_args()
    site = Path(__file__).resolve().parent / "dist"
    if not (site / "index.html").is_file():
        raise SystemExit("Kaoru's preview files are missing from dist/.")
    handler = partial(PreviewHandler, directory=str(site))
    with ThreadingHTTPServer((HOST, PORT), handler) as server:
        print(f"Kaoru is running at {PREVIEW_URL}/")
        print("Keep this window open while you use the preview. Press Control-C to stop.")
        if args.open:
            webbrowser.open(PREVIEW_URL)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
