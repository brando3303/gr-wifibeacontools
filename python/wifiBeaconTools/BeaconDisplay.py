#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# Copyright 2026 Brandon Bailey.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#


import json
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from pathlib import Path

from gnuradio import gr
import pmt


class BeaconDisplay(gr.basic_block):
    """Display beacon metadata on a locally hosted web page."""

    def __init__(self, host="127.0.0.1", port=8765, max_rows=100):
        gr.basic_block.__init__(
            self,
            name="BeaconDisplay",
            in_sig=[],
            out_sig=[]
        )

        self.host = host
        self.port = int(port)
        self._rows = deque(maxlen=int(max_rows))
        self._lock = threading.Lock()

        self._html_template = self._load_html_template()

        self.message_port_register_in(pmt.intern("in"))
        self.set_msg_handler(pmt.intern("in"), self._handle_msg)

        self._httpd = None
        self._http_thread = None
        self._start_server()

    def stop(self):
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._http_thread is not None:
            self._http_thread.join(timeout=1.0)
            self._http_thread = None
        return True

    def _start_server(self):
        block = self
        # simplest webserver possible with the http.server 
        class Handler(BaseHTTPRequestHandler):
            def _send(self, content_type, body):
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/":
                    self._send("text/html; charset=utf-8", block._html_template.encode("utf-8"))
                    return

                if self.path == "/api/beacons":
                    with block._lock:
                        payload = json.dumps(list(block._rows)).encode("utf-8")
                    self._send("application/json; charset=utf-8", payload)
                    return

                self.send_response(404)
                self.end_headers()

            def log_message(self, _fmt, *_args):
                return

        self._httpd = ThreadingHTTPServer((self.host, self.port), Handler)
        self._http_thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._http_thread.start()
        print("BeaconDisplay web UI: http://{}:{}".format(self.host, self.port))

    def _handle_msg(self, msg):
        row = self._row_from_dict(msg) or self._row_from_frame_message(msg)
        if row is None:
            return
        with self._lock:
            self._rows.appendleft(row)
    
    
    # HELPERS

    def _row_from_dict(self, msg):
        if not pmt.is_dict(msg):
            return None

        if self._dict_val(msg, "type", default="").lower() != "management":
            return None
        if self._dict_val(msg, "subtype", default="").lower() != "beacon":
            return None

        return {
            "ssid": self._dict_val(msg, "ssid", default=""),
            "address1": self._dict_val(msg, "address 1", "address1", default=""),
            "address2": self._dict_val(msg, "address 2", "address2", default=""),
            "address3": self._dict_val(msg, "address 3", "address3", default=""),
        }
    
    

    #get from pmt message
    def _dict_val(self, pmt_dict, *keys, default=None):
        for key in keys:
            key_pmt = pmt.intern(key)
            if not pmt.dict_has_key(pmt_dict, key_pmt):
                continue
            val = self._to_str(pmt.dict_ref(pmt_dict, key_pmt, pmt.PMT_NIL))
            if val is not None:
                return val
        return default



    def _row_from_frame_message(self, msg):
        payload = msg
        if pmt.is_pair(msg):
            payload = pmt.cdr(msg)
        if not pmt.is_u8vector(payload):
            return None
        frame = bytes(pmt.u8vector_elements(payload))
        if len(frame) < 36:
            return None

        fc0 = frame[0]
        if ((fc0 >> 2) & 0x3) != 0 or ((fc0 >> 4) & 0xF) != 8:
            return None

        return {
            "ssid": self._parse_ssid(frame),
            "address1": self._mac(frame[4:10]),
            "address2": self._mac(frame[10:16]),
            "address3": self._mac(frame[16:22]),
        }

    def _parse_ssid(self, frame):
        pos = 36
        end = len(frame)
        while pos + 2 <= end:
            tag = frame[pos]
            length = frame[pos + 1]
            pos += 2
            if pos + length > end:
                break
            value = frame[pos:pos + length]
            if tag == 0:
                try:
                    return value.decode("utf-8", errors="replace")
                except Exception:
                    return ""
            pos += length
        return ""

    def _mac(self, six_bytes):
        if len(six_bytes) != 6:
            return ""
        return ":".join("{:02x}".format(b) for b in six_bytes)

    def _to_str(self, value):
        if value is None or pmt.eq(value, pmt.PMT_NIL):
            return None
        if pmt.is_symbol(value):
            return pmt.symbol_to_string(value)
        try:
            py_value = pmt.to_python(value)
            return None if py_value is None else str(py_value)
        except Exception:
            return str(value)

    def _load_html_template(self):
        template_path = Path(__file__).resolve().parent / "BeaconDisplay.html"
        try:
            return template_path.read_text(encoding="utf-8")
        except OSError:
            return """<!doctype html><html><head><meta charset=\"utf-8\"><title>BeaconDisplay</title></head><body><h1>BeaconDisplay</h1><p>Template missing: BeaconDisplay.html</p></body></html>"""
