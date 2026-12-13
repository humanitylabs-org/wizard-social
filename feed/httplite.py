"""The small part of `requests` Signal uses, on the standard library only.

An installed Wizard runs Signal from its source on the stock Python image, which has no `requests`. `server.py`
puts this module in its place only when `requests` cannot be imported, so a checkout with `requests` installed
behaves exactly as before. Covered: get/post/request, Session, params, headers, json=, data=, timeout,
allow_redirects, stream + iter_content, Response.status_code/headers/text/content/json()/is_redirect/
raise_for_status, RequestException. Redirects are followed only when allow_redirects is true (the default for
get/post, like requests), at most 10.
"""
import http.client
import json as _json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message

MAX_REDIRECTS = 10


class RequestException(IOError):
    pass


class ConnectionError(RequestException):  # noqa: A001 (mirrors requests' name)
    pass


class Timeout(RequestException):
    pass


class HTTPError(RequestException):
    pass


class _Headers(dict):
    """Case-insensitive read access, like requests' CaseInsensitiveDict."""

    def __init__(self, items=()):
        super().__init__()
        for k, v in items:
            self[k] = v

    def __setitem__(self, k, v):
        super().__setitem__(k.lower(), v)

    def __getitem__(self, k):
        return super().__getitem__(k.lower())

    def get(self, k, default=None):
        return super().get(k.lower(), default)

    def __contains__(self, k):
        return super().__contains__(str(k).lower())


class Response:
    def __init__(self, url, status, headers, body):
        self.url, self.status_code, self.headers, self.content = url, status, _Headers(headers), body

    @property
    def text(self):
        msg = Message()
        msg['content-type'] = self.headers.get('Content-Type', '')
        return self.content.decode(msg.get_content_charset() or 'utf-8', 'replace')

    def json(self):
        return _json.loads(self.content.decode('utf-8'))

    @property
    def ok(self):
        return self.status_code < 400

    @property
    def is_redirect(self):
        return 'location' in self.headers and self.status_code in (301, 302, 303, 307, 308)

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self.content), chunk_size):
            yield self.content[i:i + chunk_size]

    def raise_for_status(self):
        if self.status_code >= 400:
            raise HTTPError(f'{self.status_code} for url: {self.url}')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _send(method, url, headers, body, timeout):
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    req = urllib.request.Request(url, data=body, method=method.upper(), headers=headers)
    try:
        with opener.open(req, timeout=timeout) as r:
            return Response(r.geturl(), r.status, r.headers.items(), r.read())
    except urllib.error.HTTPError as e:  # 3xx (redirects not followed here), 4xx and 5xx are answers, not failures
        try:
            raw = e.read()
        except (OSError, http.client.HTTPException):
            raw = b''
        return Response(url, e.code, (e.headers or {}).items(), raw)
    except TimeoutError as e:
        raise Timeout(str(e)) from None
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as e:
        raise ConnectionError(str(getattr(e, 'reason', e))) from None


def request(method, url, params=None, data=None, json=None, headers=None, timeout=None, allow_redirects=True,
            stream=False, **_ignored):
    if params:
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.urlencode([(k, v) for k, v in params.items() if v is not None], doseq=True)
        url = urllib.parse.urlunsplit(parts._replace(query=(parts.query + '&' if parts.query else '') + query))
    headers = dict(headers or {})
    body = data
    if json is not None:
        body = _json.dumps(json).encode('utf-8')
        headers.setdefault('Content-Type', 'application/json')
    elif isinstance(body, str):
        body = body.encode('utf-8')
    elif isinstance(body, dict):
        body = urllib.parse.urlencode(body).encode()
        headers.setdefault('Content-Type', 'application/x-www-form-urlencoded')
    headers.setdefault('User-Agent', 'Wizard-Signal/1.0')
    for _ in range(MAX_REDIRECTS + 1):
        r = _send(method, url, headers, body, timeout)
        if not (allow_redirects and r.is_redirect):
            return r
        url = urllib.parse.urljoin(url, r.headers['Location'])
        if r.status_code in (301, 302, 303) and method.upper() != 'HEAD':
            method, body = 'GET', None
            headers.pop('Content-Type', None)
    raise RequestException('Too many redirects')


def get(url, **kw):
    return request('GET', url, **kw)


def post(url, **kw):
    return request('POST', url, **kw)


class Session:
    def __init__(self):
        self.headers = {}

    def request(self, method, url, headers=None, **kw):
        return request(method, url, headers={**self.headers, **(headers or {})}, **kw)

    def get(self, url, **kw):
        return self.request('GET', url, **kw)

    def post(self, url, **kw):
        return self.request('POST', url, **kw)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
