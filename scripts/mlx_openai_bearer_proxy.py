#!/usr/bin/env python3
"""Tiny OpenAI-compatible bearer front for mlx_lm.server (stdlib only).

mlx_lm.server speaks OpenAI chat/completions but does not require a key.
Bind mlx on loopback, then expose this proxy on the Tailscale interface so
TradingAgents (and later agentRobin) can use OPENAI_COMPATIBLE_API_KEY /
TRADINGAGENTS_MLX_API_KEY the same way they use a cloud key.

Example on macminim4pro:

  # terminal A — model only on localhost
  mlx_lm.server --model huihui-ai/Huihui-gemma-4-12B-it-abliterated \\
      --host 127.0.0.1 --port 18080

  # terminal B — Tailscale-facing auth proxy
  export MLX_OPENAI_API_KEY='sk-mlx-…your-long-secret…'
  python3 scripts/mlx_openai_bearer_proxy.py \\
      --listen 0.0.0.0:8080 --upstream http://127.0.0.1:18080
"""

from __future__ import annotations

import argparse
import http.client
import http.server
import os
import sys
import urllib.parse
from typing import Tuple


def _parse_listen(spec: str) -> Tuple[str, int]:
    if ":" not in spec:
        raise SystemExit(f"listen must be host:port, got {spec!r}")
    host, _, port_s = spec.rpartition(":")
    return host or "0.0.0.0", int(port_s)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--listen",
        default=os.environ.get("MLX_PROXY_LISTEN", "0.0.0.0:8080"),
        help="bind address (default 0.0.0.0:8080)",
    )
    ap.add_argument(
        "--upstream",
        default=os.environ.get("MLX_UPSTREAM", "http://127.0.0.1:18080"),
        help="mlx_lm.server base (no /v1 suffix required)",
    )
    ap.add_argument(
        "--api-key",
        default=os.environ.get("MLX_OPENAI_API_KEY")
        or os.environ.get("TRADINGAGENTS_MLX_API_KEY")
        or "",
        help="required Bearer token (or set MLX_OPENAI_API_KEY)",
    )
    args = ap.parse_args()
    if not args.api_key.strip():
        print(
            "Refusing to start without --api-key / MLX_OPENAI_API_KEY "
            "(Tailscale exposure would be open).",
            file=sys.stderr,
        )
        return 2

    listen_host, listen_port = _parse_listen(args.listen)
    up = urllib.parse.urlparse(args.upstream)
    if up.scheme not in ("http", "https") or not up.hostname:
        print(f"bad upstream URL: {args.upstream!r}", file=sys.stderr)
        return 2
    up_host = up.hostname
    up_port = up.port or (443 if up.scheme == "https" else 80)
    expected = args.api_key.strip()

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *a) -> None:  # quieter
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % a))

        def _unauthorized(self) -> None:
            body = b'{"error":{"message":"Incorrect API key provided","type":"invalid_request_error","code":"invalid_api_key"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                token = auth[7:].strip()
            else:
                token = ""
            return token == expected

        def _proxy(self) -> None:
            if not self._authorized():
                self._unauthorized()
                return
            length = int(self.headers.get("Content-Length") or "0")
            payload = self.rfile.read(length) if length else None
            path = self.path
            # mlx_lm.server serves /v1/...; accept either style from clients.
            conn_cls = http.client.HTTPSConnection if up.scheme == "https" else http.client.HTTPConnection
            conn = conn_cls(up_host, up_port, timeout=600)
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower() not in ("host", "authorization", "content-length", "connection")
            }
            headers["Host"] = f"{up_host}:{up_port}"
            if payload is not None:
                headers["Content-Length"] = str(len(payload))
            try:
                conn.request(self.command, path, body=payload, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
            except Exception as exc:  # noqa: BLE001
                body = (
                    '{"error":{"message":%s,"type":"proxy_error"}}'
                    % json_escape(str(exc))
                ).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            finally:
                conn.close()
            self.send_response(resp.status)
            for hk, hv in resp.getheaders():
                if hk.lower() in ("transfer-encoding", "connection", "content-length"):
                    continue
                self.send_header(hk, hv)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            self._proxy()

        def do_POST(self) -> None:  # noqa: N802
            self._proxy()

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()

    print(
        f"mlx bearer proxy listening on {listen_host}:{listen_port} → {args.upstream} "
        f"(key fingerprint …{expected[-4:]})",
        flush=True,
    )
    http.server.ThreadingHTTPServer((listen_host, listen_port), Handler).serve_forever()
    return 0


def json_escape(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


if __name__ == "__main__":
    raise SystemExit(main())
