#!/usr/bin/env python3
"""PangeAI toolkit from the command line: the same MCP server Claude uses (https://mcp.pangeai.com/mcp),
so every receipt in log/calls.jsonl can be made, and re-checked, by a program, with nothing copied by hand.

    python3 scripts/pangeai.py login                         sign in once in the browser; the token goes to
                                                             .env as PANGEAI_TOKEN (git-ignored, never committed)
    python3 scripts/pangeai.py call check_city --args '{"boundary_ref": "b9bd66a0cd971fbe"}'
    python3 scripts/pangeai.py call read_sites --args-file /tmp/sites.json --note "why"
                                                             run a tool; the exact arguments go to the call log
                                                             and the raw reply to log/raw/<call_id>.json
    python3 scripts/pangeai.py replay [--only ID ...]        re-run logged calls: the same call_id must come back;
                                                             each match is written to log/verified/<call_id>.json
    python3 scripts/pangeai.py tools                         list the tools

Or put PANGEAI_TOKEN=<token> in .env (or the environment) instead of `login`.

Standard library only. OAuth 2.1 with dynamic client registration and PKCE, as the server advertises.
"""
import argparse
import base64
import hashlib
import http.server as httpserver
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

MCP = "https://mcp.pangeai.com/mcp"
AUTH_META = "https://mcp.pangeai.com/.well-known/oauth-authorization-server"
ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "log/calls.jsonl"
IDS = ROOT / "pangeai_ids.txt"   # AGENTS.md: every call_id and every new ref, one tab-separated line each
RAW = ROOT / "log/raw"
VERIFIED = ROOT / "log/verified"
ENV = ROOT / ".env"   # PANGEAI_* keys: the sign-in lives here (git-ignored), next to anything else you keep in it
KEYS = {"client_id": "PANGEAI_CLIENT_ID", "token": "PANGEAI_TOKEN", "refresh": "PANGEAI_REFRESH_TOKEN",
        "expires": "PANGEAI_TOKEN_EXPIRES", "token_endpoint": "PANGEAI_TOKEN_ENDPOINT"}
REDIRECT_PORT = 8765
REDIRECT = f"http://127.0.0.1:{REDIRECT_PORT}/callback"


# ------------------------------------------------------------------ http
def http(method, url, body=None, headers=None, form=False):
    data = None
    # Cloudflare in front of PangeAI refuses Python's default user agent (403, error 1010)
    h = {"user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.7; rv:135.0) Gecko/20100101 Firefox/135.0", **(headers or {})}
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode()
            h["content-type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode()
            h["content-type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, dict(r.headers), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()


# ------------------------------------------------------------------ auth
def read_env():
    """NAME=VALUE lines of .env (other lines, such as notes, are left alone and ignored)."""
    out = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:]
            if "=" in line and not line.startswith("#") and line.split("=", 1)[0].isidentifier():
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load_state():
    env = {**read_env(), **{k: v for k, v in os.environ.items() if k.startswith("PANGEAI_")}}
    s = {k: env[v] for k, v in KEYS.items() if env.get(v)}
    if "expires" in s:
        s["expires"] = float(s["expires"])
    return s


def save_state(s):
    """Write the PANGEAI_* keys into .env, replacing earlier values and keeping every other line."""
    lines = ENV.read_text().splitlines() if ENV.exists() else []
    mine = {KEYS[k]: str(v) for k, v in s.items() if k in KEYS and v is not None}
    kept = [l for l in lines if l.strip().removeprefix("export ").split("=", 1)[0].strip() not in mine]
    ENV.write_text("\n".join(kept + [f"{k}={v}" for k, v in mine.items()]) + "\n")
    ENV.chmod(0o600)


def login():
    _, _, meta = http("GET", AUTH_META)
    meta = json.loads(meta)
    s = load_state()
    if not s.get("client_id"):
        code, _, reg = http("POST", meta["registration_endpoint"], {
            # a native app (RFC 8252): it may redirect to the loopback address, where web clients need https
            "client_name": "simcity validate (Ambrosia)", "application_type": "native", "redirect_uris": [REDIRECT],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none", "scope": "read write offline_access"})
        if code >= 300:
            sys.exit(f"client registration failed: {code} {reg[:300]}")
        s["client_id"] = json.loads(reg)["client_id"]
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = meta["authorization_endpoint"] + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": s["client_id"], "redirect_uri": REDIRECT, "scope": "read write offline_access",
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "resource": MCP})
    got = {}

    class H(httpserver.BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            got.update(q)
            self.send_response(200)
            self.send_header("content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<p>Signed in to PangeAI. You can close this tab.</p>")

        def log_message(self, *a):
            pass

    srv = httpserver.HTTPServer(("127.0.0.1", REDIRECT_PORT), H)
    threading.Thread(target=srv.handle_request, daemon=True).start()
    print("Opening the browser to sign in to PangeAI. If it does not open, visit:\n" + url)
    webbrowser.open(url)
    for _ in range(600):
        if got:
            break
        time.sleep(0.5)
    srv.server_close()
    if got.get("state") != state or "code" not in got:
        sys.exit(f"sign-in failed: {got}")
    code, _, tok = http("POST", meta["token_endpoint"], {
        "grant_type": "authorization_code", "code": got["code"], "redirect_uri": REDIRECT,
        "client_id": s["client_id"], "code_verifier": verifier, "resource": MCP}, form=True)
    if code >= 300:
        sys.exit(f"token exchange failed: {code} {tok[:300]}")
    t = json.loads(tok)
    s.update(token=t["access_token"], refresh=t.get("refresh_token"), expires=time.time() + t.get("expires_in", 3600) - 60,
             token_endpoint=meta["token_endpoint"])
    save_state(s)
    print("Signed in.")


def token():
    s = load_state()                          # .env, or PANGEAI_* in the environment
    if not s.get("token"):
        sys.exit("not signed in: run  python3 scripts/pangeai.py login")
    if time.time() > s.get("expires", 0) and s.get("refresh"):
        code, _, tok = http("POST", s["token_endpoint"], {"grant_type": "refresh_token", "refresh_token": s["refresh"],
                                                          "client_id": s["client_id"], "resource": MCP}, form=True)
        if code >= 300:
            sys.exit("the sign-in has expired: run  python3 scripts/pangeai.py login")
        t = json.loads(tok)
        s.update(token=t["access_token"], refresh=t.get("refresh_token", s["refresh"]), expires=time.time() + t.get("expires_in", 3600) - 60)
        save_state(s)
    return s["token"]


# ------------------------------------------------------------------ mcp
class Client:
    def __init__(self):
        self.session = None
        self.n = 0
        self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "simcity-validate", "version": "1"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _send(self, msg):
        h = {"accept": "application/json, text/event-stream", "authorization": f"Bearer {token()}"}
        if self.session:
            h["mcp-session-id"] = self.session
        code, headers, body = http("POST", MCP, msg, h)
        if code == 401:
            sys.exit("PangeAI refused the token: run  python3 scripts/pangeai.py login")
        self.session = self.session or {k.lower(): v for k, v in headers.items()}.get("mcp-session-id")
        if "id" not in msg:
            return None
        if body.lstrip().startswith("{"):
            return json.loads(body)
        for line in body.splitlines():          # text/event-stream: the reply is a data: line
            if line.startswith("data:"):
                d = json.loads(line[5:])
                if d.get("id") == msg["id"]:
                    return d
        raise RuntimeError(f"no reply in: {body[:300]}")

    def _rpc(self, method, params):
        self.n += 1
        r = self._send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        if "error" in r:
            raise RuntimeError(r["error"])
        return r["result"]

    def tools(self):
        return self._rpc("tools/list", {})["tools"]

    def call(self, tool, args):
        """Call a tool until it has finished ("call again with the same arguments" while parts are pending)."""
        for _ in range(120):
            res = self._rpc("tools/call", {"name": tool, "arguments": args})
            text = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
            if text.startswith("retry:"):   # "retry: call this tool again with the same arguments after N seconds.{...}"
                m = re.search(r"after (\d+) seconds", text)
                time.sleep(int(m.group(1)) if m else 10)
                continue
            try:
                reply = json.loads(text)
            except json.JSONDecodeError:
                reply = {"ok": not res.get("isError"), "text": text}
            if reply.get("pending") and reply.get("ok", True):
                time.sleep(max(2, reply.get("retry_after_s") or 5))
                continue
            return reply
        raise RuntimeError(f"{tool} still pending after 120 tries")


# ------------------------------------------------------------------ log
def refs_in(reply):
    """The refs a reply hands back (shapes_ref, boundary_ref, file_ref, scene ids), whatever their depth."""
    out = {}
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(v, str) and (k.endswith("_ref") or k in ("ref", "scene_id")) and v:
                    out.setdefault(v, k)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk({"payload": reply.get("payload") or {}, "files": [{"ref": f.get("ref")} for f in reply.get("files") or []]})
    return out


def log_ids(tool, cid, reply, args, note):
    have = {l.split("\t")[0] for l in IDS.read_text().splitlines()} if IDS.exists() else set()
    day = datetime.now(timezone.utc).date().isoformat()
    given = {v for v in args.values() if isinstance(v, str)}
    lines = []
    if cid not in have:
        lines.append(f"{cid}\tcall\t{tool}\t{day}\t{(note or reply.get('summary') or '')[:200]}")
        have.add(cid)
    for ref, kind in refs_in(reply).items():
        if ref not in have and ref not in given:
            lines.append(f"{ref}\tref\t{tool}\t{day}\t{kind} from {tool} call {cid}")
            have.add(ref)
    if lines:
        with open(IDS, "a") as f:
            f.write("".join(l.replace("\n", " ") + "\n" for l in lines))


def append_log(entry):
    with open(LOG, "a") as f:
        f.write(json.dumps(entry) + "\n")


def record(tool, args, reply, note=None):
    cid = reply.get("call_id")
    if not cid:
        sys.exit(f"{tool} returned no call_id (not a finished answer): {json.dumps(reply)[:400]}")
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / f"{cid}.json").write_text(json.dumps({"tool": tool, "args": args, "reply": reply}, indent=1))
    entry = {"call_id": cid, "tool": tool, "args": args, "args_exact": True, "data_version": reply.get("data_version"),
             "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "summary": reply.get("summary"),
             "result": {k: r for r, k in refs_in(reply).items()} or None, "raw": f"log/raw/{cid}.json", **({"note": note} if note else {})}
    log_ids(tool, cid, reply, args, note)
    entries = [json.loads(l) for l in open(LOG) if l.strip()] if LOG.exists() else []
    for i, e in enumerate(entries):
        if e["call_id"] == cid:
            # the same call made again (a receipt depends only on the call and the data): the hand-made
            # entry becomes exact, keeping its note
            entries[i] = {**entry, **({"note": e["note"]} if e.get("note") and not note else {})}
            LOG.write_text("".join(json.dumps(x) + "\n" for x in entries))
            break
    else:
        append_log(entry)
    return cid


def verify(entry, reply):
    cid = entry["call_id"]
    same = reply.get("call_id") == cid
    if same:
        VERIFIED.mkdir(parents=True, exist_ok=True)
        (VERIFIED / f"{cid}.json").write_text(json.dumps({
            "call_id": cid, "tool": entry["tool"], "args": entry["args"],
            "verified": datetime.now(timezone.utc).isoformat(timespec="seconds"), "data_version": reply.get("data_version"),
            "reply": reply}, indent=1))
    return same, reply.get("call_id")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login")
    sub.add_parser("tools")
    c = sub.add_parser("call")
    c.add_argument("tool")
    c.add_argument("--args", default=None)
    c.add_argument("--args-file", default=None)
    c.add_argument("--note", default=None)
    r = sub.add_parser("replay")
    r.add_argument("--only", nargs="*")
    a = ap.parse_args()
    if a.cmd == "login":
        return login()
    cl = Client()
    if a.cmd == "tools":
        for t in cl.tools():
            print(t["name"])
        return
    if a.cmd == "call":
        args = json.loads(Path(a.args_file).read_text()) if a.args_file else json.loads(a.args or "{}")
        reply = cl.call(a.tool, args)
        cid = record(a.tool, args, reply, a.note)
        print(json.dumps({"call_id": cid, "summary": reply.get("summary"), "raw": f"log/raw/{cid}.json"}))
        return
    if a.cmd == "replay":
        entries = [json.loads(l) for l in open(LOG) if l.strip()]
        bad = 0
        for e in entries:
            if a.only and e["call_id"] not in a.only:
                continue
            if e.get("superseded"):
                print(f"  skip  {e['call_id']}  superseded: {e['superseded']}")
                continue
            if not e.get("args_exact"):
                print(f"  FAIL  {e['call_id']}  {e['tool']}: logged without its exact arguments (re-make it with `call`)")
                bad += 1
                continue
            same, got = verify(e, cl.call(e["tool"], e["args"]))
            print(f"  {'ok  ' if same else 'FAIL'}  {e['call_id']}  {e['tool']}{'' if same else f'  (came back {got})'}")
            bad += not same
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
