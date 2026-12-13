"""Jev, the scorer the feed asks about every post (moved here with the feed from Wizard Signal, wizard-signal#5/#22).

Keys come only from the environment (the install form's TYPESAFE_API_KEY, or Following > Keys, which server.py puts in
the environment). Without a key the call never leaves the box and the feed stays newest first.
"""
import json
import os
import sys

try:
    import requests
except ImportError:  # the stock Python image of an installed Wizard
    import httplite as requests

JEV_MODEL = os.environ.get('SOCIAL_JEV_MODEL', 'jev-1.13.0')
JEV_URL = 'https://api.typesafe.ai/v1/systemone'
MISSING = {'socialdata': 'SocialData key', 'typesafe': 'Jev (Typesafe) key'}


def load():
    """The provider module socialfeed.score_post calls (this one)."""
    return sys.modules[__name__]


def missing(kind):
    return f'No {MISSING[kind]} yet: add it in Wizard Social\'s Following > Keys. The feed keeps working without it.'


def http_json(method, url, headers=None, payload=None, timeout=90):
    """(status, parsed JSON or {}). A Jev call without its key never leaves the box."""
    headers = dict(headers or {})
    if url == JEV_URL and os.environ.get('SOCIAL_JEV_URL'):
        url = os.environ['SOCIAL_JEV_URL']  # a local fake Jev in QA
    if url == JEV_URL and headers.get('Authorization', '').strip() in ('', 'Bearer'):
        return 401, {'error': missing('typesafe')}
    try:
        r = requests.request(method, url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as exc:
        return 0, {'error': f'{type(exc).__name__}: could not reach {url.split("/")[2]}'}
    try:
        data = r.json()
    except ValueError:
        data = {}
    return r.status_code, data if isinstance(data, (dict, list)) else {}


def provider_failure(code, data):
    message = data.get('error') or data.get('message') if isinstance(data, dict) else ''
    if isinstance(message, dict):
        message = message.get('message') or json.dumps(message)[:160]
    if code == 0:
        return str(message or 'Provider could not be reached')[:200]
    return f'Provider HTTP {code}' + (f': {str(message)[:160]}' if message else '')

