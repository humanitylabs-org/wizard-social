#!/usr/bin/env python3
"""Fake providers for trying Wizard Social's feed end to end (synthetic posts only, no keys, never real accounts).

    python3 qa_fake_server.py --port 19707 [--bind 127.0.0.1]

Serves every network qa_fake_social.py fakes (its docstring lists the SOCIAL_* variables that point the app at it)
plus a fake Jev at /v1/systemone (SOCIAL_JEV_URL=http://<host>:<port>/v1/systemone, any TYPESAFE_API_KEY): every
question answers 0.9, except a feed-rule question about a post that mentions what a "no posts about <thing>" rule names.
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import qa_fake_social


class Fake(BaseHTTPRequestHandler):
    def reply(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if qa_fake_social.handle_get(self):
            return
        u = urlsplit(self.path)
        if u.path != '/twitter/search':
            return self.reply(404, {'message': 'not found'})
        if not self.headers.get('Authorization', '').startswith('Bearer '):
            return self.reply(401, {'message': 'missing key'})
        import re
        from urllib.parse import parse_qs
        query = parse_qs(u.query).get('query', [''])[0]
        handles = [h for h in re.findall(r'from:([A-Za-z0-9_]+)', query) if h.lower().startswith('fixture_x')]
        self.reply(200, {'tweets': qa_fake_social.x_posts(handles), 'next_cursor': None})

    do_HEAD = do_GET

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'{}')
        if qa_fake_social.handle_post(self, body):
            return
        if urlsplit(self.path).path != '/v1/systemone':
            return self.reply(404, {'error': 'not found'})
        text = json.dumps(body.get('state', {}))
        answers = {k: {'noul': 0.9} for k in body['questions']}
        for k, q in body['questions'].items():
            rule = qa_fake_social.jev_rule_answer(q, text)
            if rule is not None:
                answers[k] = {'noul': rule}
        self.reply(200, {'model': body['model'], 'answers': answers})

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=19707)
    ap.add_argument('--bind', default='127.0.0.1')
    a = ap.parse_args()
    ThreadingHTTPServer((a.bind, a.port), Fake).serve_forever()
