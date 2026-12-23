"""Wizard Social's feed (wizard-social#7): imports, fetches, rules, keys and the HTTP/MCP surface, against synthetic
providers only. Run: SOCIAL_TEST_SCRATCH=$TMPDIR python3 -m unittest test_socialfeed (from feed/)."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import server as s  # puts httplite in place of requests on a stock Python
import requests

import qa_fake_server
import qa_fake_social
import safeguards
import socialfeed as sf


class SocialFeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = ThreadingHTTPServer(('127.0.0.1', 0), qa_fake_server.Fake)
        threading.Thread(target=cls.fake.serve_forever, daemon=True).start()
        f = f'http://127.0.0.1:{cls.fake.server_port}'
        cls.env = {'SOCIAL_YOUTUBE_WEB_BASE': f, 'SOCIAL_REDDIT_BASE': f, 'SOCIAL_BSKY_BASE': f, 'SOCIAL_MASTODON_BASE': f,
                   'SOCIAL_APIFY_BASE': f, 'APIFY_TOKEN': 'fixture', 'SOCIAL_JEV_URL': f + '/v1/systemone', 'TYPESAFE_API_KEY': 'fixture',
                   'SOCIALDATA_API_KEY': 'fixture'}
        cls.samples = tempfile.mkdtemp(dir=os.environ.get('SOCIAL_TEST_SCRATCH'))
        qa_fake_social.samples(cls.samples)

    @classmethod
    def tearDownClass(cls):
        cls.fake.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get('SOCIAL_TEST_SCRATCH'))
        self.old = s.DATA
        s.DATA = Path(self.tmp.name)
        self.envp = patch.dict(os.environ, self.env)
        self.envp.start()
        self.installed = patch.dict(s.INSTALLED, {k: os.environ.get(k, '') for k in s.KEYS})
        self.installed.start()
        import xpool
        self.search = patch.object(xpool, 'SEARCH', f'http://127.0.0.1:{self.fake.server_port}/twitter/search')
        self.search.start()
        s.init()

    def tearDown(self):
        self.search.stop()
        self.installed.stop()
        self.envp.stop()
        s.DATA = self.old
        self.tmp.cleanup()

    def upload(self, name):
        return sf.import_follows(s.DATA, name.split('-')[0], upload=(Path(self.samples) / name).read_bytes(), filename=name)

    def test_no_switch_and_rules_tools_listed(self):
        sw = s.switches()['switches']
        # the Connect screen (wizard-social#11) is on for everyone, like the feed; only X through TwitterAPI.io is a
        # switch (wizard-os#1826), off by default
        self.assertEqual([(x['id'], x['on'], x['default']) for x in sw], [('x-twitterapi', False, False)])
        names = [t['name'] for t in s.mcp({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})['result']['tools']]
        self.assertEqual(names, ['social_rules_get', 'social_rules_set', 'social_connect_status', 'social_import_following',
                                 'social_signin_link', 'social_post_get'])

    def mcp_tool(self, name, args=None):
        out = s.mcp({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': name, 'arguments': args or {}}})['result']
        self.assertFalse(out['isError'], out)
        return out['structuredContent']

    def test_connect_screen_finds_handles_and_imports_in_one_tap(self):
        import connect
        connect._MESSENGER.update(at=0.0, value={})
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), f'http://127.0.0.1:{self.fake.server_port}')
        qa_fake_social.GOOGLE.update(allowed=False, requests=[])
        with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}), patch.object(s, 'imported', side_effect=lambda out: out) as soon:
            names = [t['name'] for t in s.mcp({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})['result']['tools']]
            self.assertEqual(names[2:5], ['social_connect_status', 'social_import_following', 'social_signin_link'])
            st = {n['id']: n for n in self.mcp_tool('social_connect_status')['networks']}
            self.assertEqual(list(st), list(connect.NETWORKS))
            self.assertEqual((st['x']['state'], st['x']['label'], st['x']['handle_from']), ('found', 'Found you as @fixture_me. Tap to import', 'messenger'))
            self.assertEqual((st['instagram']['handle'], st['instagram']['path']), ('fixture_me_ig', 'signin'))
            self.assertEqual((st['bluesky']['state'], st['bluesky']['needs_username']), ('connect', True))
            # X: no username needed, read through SocialData (two pages), and the feed is asked to fetch at once
            x = self.mcp_tool('social_import_following', {'network': 'x'})
            self.assertEqual((x['added'], x['total'], x['handle']), (3, 3, 'fixture_me'))
            self.assertEqual((soon.call_args[0][0]['network'], soon.call_args[0][0]['added']), ('x', 3))  # wakes the feed loop
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'x'})['added'], 0)
            self.assertEqual({n['id']: n for n in connect.status(s.DATA)['networks']}['x']['label'], 'Connected · 3 accounts')
            # YouTube: the first tap asks for the Google permission once; the next one imports
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'youtube'})['needs'], 'allow')
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'youtube'})['added'], 2)
            # Instagram: a sign-in link to the owner's following page, then the names the agent read; no duplicates
            link = self.mcp_tool('social_signin_link', {'network': 'instagram'})
            self.assertEqual(link['page'], 'https://www.instagram.com/fixture_me_ig/following/')
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'instagram'})['needs'], 'signin')
            read = ['fixture_ig_anna', '@fixture_ig_ben', 'https://www.instagram.com/fixture_ig_cleo/']
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'instagram', 'accounts': read})['added'], 3)
            again = self.mcp_tool('social_import_following', {'network': 'instagram', 'accounts': read})
            self.assertEqual((again['added'], again['total']), (0, 3))
            # Bluesky: typed once, then remembered as the owner's handle
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'bluesky'})['needs'], 'username')
            bs = self.mcp_tool('social_import_following', {'network': 'bluesky', 'username': 'me.bsky.social'})
            self.assertEqual(bs['added'], 2)
            self.assertEqual(connect.found(s.DATA, {})['bluesky'], ('me.bsky.social', 'owner'))
        with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': str(Path(self.tmp.name) / 'none.json')}):
            st = {n['id']: n for n in connect.status(s.DATA)['networks']}
            self.assertIsNone(st['tiktok']['handle'])  # no Messenger: nothing found, nothing made up
            # no Browser app either: no sign-in from here, the way that works instead (wizard-os#1816)
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'tiktok'})['needs'], 'unavailable')
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'reddit'})['needs'], 'unavailable')

    def test_signin_in_the_browser_app_then_social_reads_the_page_once(self):
        import connect
        connect._MESSENGER.update(at=0.0, value={})
        base = f'http://127.0.0.1:{self.fake.server_port}'
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), base)
        qa_fake_social.BROWSER.update(session=None, done=False, page=None, reads=0, checks=0, blocked=set())
        with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}), patch.object(s, 'imported', side_effect=lambda out: out) as soon:
            first = self.mcp_tool('social_import_following', {'network': 'instagram'})
            self.assertEqual((first['needs'], first['handoff_url']), ('signin', '/browser/handoff/#fixturefixture0001'))
            # The screen opens the viewer under Wizard Social's own address, never the gateway's /browser/ route
            self.assertEqual(first['view_url'], 'handoff/#fixturefixture0001')
            self.assertEqual(qa_fake_social.BROWSER['page'], 'https://www.instagram.com/fixture_me_ig/following/')
            # The owner is still signing in: the same sign-in, no new link and nothing read yet
            wait = self.mcp_tool('social_import_following', {'network': 'instagram'})
            self.assertEqual((wait['waiting'], wait['handoff_url'], wait['view_url']), (True, first['handoff_url'], first['view_url']))  # same link again
            self.assertEqual(qa_fake_social.BROWSER['reads'], 0)
            # The owner taps Done in the viewer; the sheet's next ask reads the page once and imports it
            urllib.request.urlopen(urllib.request.Request(base + '/handoff/done', data=b'{}', method='POST'))
            done = connect.signin_finish(s.DATA, 'instagram')
            self.assertEqual((done['added'], done['total']), (3, 3))  # /explore/ and the owner themself are not accounts
            self.assertEqual(sorted(a['account'] for a in sf.accounts(s.DATA, 'instagram')), qa_fake_social.IG_ACCOUNTS)
            self.assertIsNone(connect.signin_finish(s.DATA, 'instagram'))  # read once, then nothing is waiting
            # A second run (a new sign-in, Done, read) adds no duplicates
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'instagram'})['needs'], 'signin')
            qa_fake_social.BROWSER['done'] = True
            again = self.mcp_tool('social_import_following', {'network': 'instagram'})
            self.assertEqual((again['added'], again['total']), (0, 3))
            self.assertEqual(qa_fake_social.BROWSER['reads'], 2)
            # Reddit needs no username: the subscriptions page, two subreddits
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'reddit'})['needs'], 'signin')
            qa_fake_social.BROWSER['done'] = True
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'reddit'})['added'], 2)
            self.assertEqual((soon.call_args[0][0]['network'], soon.call_args[0][0]['added']), ('reddit', 2))

    def test_youtube_subscriptions_come_through_the_google_app(self):
        no_google = patch.dict(os.environ, {'WIZARD_GRANTS_FILE': str(Path(self.tmp.name) / 'none.json')})
        with no_google:
            self.assertFalse(sf.google_link()[0])
            self.assertFalse({n['id']: n for n in sf.networks(s.DATA)}['youtube']['importable']['google'])
            with self.assertRaisesRegex(ValueError, 'Install the Google app'):
                sf.import_follows(s.DATA, 'youtube', google=True)
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), f'http://127.0.0.1:{self.fake.server_port}')
        qa_fake_social.GOOGLE.update(allowed=False, requests=[])
        with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}):
            self.assertTrue({n['id']: n for n in sf.networks(s.DATA)}['youtube']['importable']['google'])
            with self.assertRaisesRegex(ValueError, 'allow it'):
                sf.import_follows(s.DATA, 'youtube', google=True)  # first time: Wizard Social asks the Google app
            self.assertEqual(qa_fake_social.GOOGLE['requests'][0]['operations'], ['youtube.subscriptions'])
            first = sf.import_follows(s.DATA, 'youtube', google=True)
            self.assertEqual((first['added'], first['total']), (2, 2))
            again = sf.import_follows(s.DATA, 'youtube', text='https://www.youtube.com/channel/UCfixture000000000000001')
            self.assertEqual((again['added'], again['total']), (0, 2))  # merges with the Google import
            names = {a['account']: a['name'] for a in sf.accounts(s.DATA, 'youtube')}
            self.assertEqual(names['UCfixture000000000000001'], 'FAKE fixturechan')
            with self.assertRaisesRegex(ValueError, 'Only YouTube'):
                sf.import_follows(s.DATA, 'x', google=True)

    def test_youtube_waiting_allow_is_remembered_for_the_next_tap(self):
        """wizard-social#17: the tile's next tap asks Wizard's Allow sheet first; a missing YouTube permission is its own need."""
        import connect
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), f'http://127.0.0.1:{self.fake.server_port}')
        yt = lambda: {n['id']: n for n in connect.status(s.DATA)['networks']}['youtube']
        with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}):
            self.assertNotIn('needs', yt())
            with patch.object(sf, 'google_subscriptions', side_effect=ValueError('In the Google app, switch on YouTube for your account, then tap Import from Google again.')):
                self.assertEqual(connect.import_following(s.DATA, 'youtube')['needs'], 'google_scope')
            self.assertEqual(yt()['needs'], 'google_scope')
            qa_fake_social.GOOGLE.update(allowed=False, requests=[])
            self.assertEqual(connect.import_following(s.DATA, 'youtube')['needs'], 'allow')
            self.assertEqual(yt()['needs'], 'allow')
            self.assertEqual(connect.import_following(s.DATA, 'youtube')['added'], 2)  # the fake's request stands in for Allow
            self.assertNotIn('needs', yt())  # imported: the tap imports again, no Allow first

    def test_blocked_signin_page_answers_a_plain_message_not_the_error_page(self):
        """wizard-social#27: Instagram answers a data-center Wizard's sign-in page with HTTP 429 (Chrome's error page)."""
        import connect
        connect._MESSENGER.update(at=0.0, value={})
        base = f'http://127.0.0.1:{self.fake.server_port}'
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), base)
        qa_fake_social.BROWSER.update(session=None, done=False, page=None, reads=0, checks=0, blocked={'instagram.com'})
        try:
            with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}), patch.object(s, 'imported', side_effect=lambda out: out):
                r = self.mcp_tool('social_import_following', {'network': 'instagram'})
                self.assertEqual((r['needs'], r['handoff_url'], r['view_url']), ('blocked', None, None))  # no frame of the error page
                self.assertIn('blocks sign-in from servers in data centers', r['message'])
                self.assertIn('computer at home', r['message'])
                self.assertEqual(qa_fake_social.BROWSER['checks'], 1)
                ig = {n['id']: n for n in connect.status(s.DATA)['networks']}['instagram']
                self.assertEqual((ig['state'], ig['label']), ('blocked', 'Blocked from this server'))
                self.assertIn('download file', ig['note'])
                self.assertIsNone(connect.signin_finish(s.DATA, 'instagram'))  # no sign-in left waiting
                self.assertTrue(self.mcp_tool('social_signin_link', {'network': 'instagram'})['blocked'])  # the agent gets it too
                # TikTok's page loads: its sheet frames the Browser as before
                t = self.mcp_tool('social_import_following', {'network': 'tiktok', 'username': 'fixture_tt_me'})
                self.assertEqual((t['needs'], t['view_url']), ('signin', 'handoff/#fixturefixture0001'))
                # Once Instagram's page loads again (a home Wizard), the tile and the sheet are back to the sign-in
                qa_fake_social.BROWSER['blocked'] = set()
                r = self.mcp_tool('social_import_following', {'network': 'instagram'})
                self.assertEqual((r['needs'], r['view_url']), ('signin', 'handoff/#fixturefixture0001'))
                ig = {n['id']: n for n in connect.status(s.DATA)['networks']}['instagram']
                self.assertNotEqual(ig['state'], 'blocked')
        finally:
            qa_fake_social.BROWSER['blocked'] = set()

    def test_x_without_a_key_signs_in_and_reads_posts_in_the_browser(self):
        """wizard-social#40: no SocialData key, X connects by signing in; the feed reads followed accounts' posts there."""
        import connect
        import xbrowser
        import xpost
        connect._MESSENGER.update(at=0.0, value={})
        base = f'http://127.0.0.1:{self.fake.server_port}'
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), base)
        qa_fake_social.BROWSER.update(session=None, done=False, page=None, reads=0, checks=0, blocked=set())
        env = {'WIZARD_GRANTS_FILE': grants, 'SOCIALDATA_API_KEY': ''}
        with patch.dict(os.environ, env), patch.object(xpost, 'EMBED', base), patch.object(s, 'imported', side_effect=lambda out: out):
            x = {n['id']: n for n in connect.status(s.DATA)['networks']}['x']
            self.assertEqual((x['path'], x['state'], x['fetches']), ('signin', 'found', False))
            self.assertIn('Sign in to X', x['note'])
            self.assertIn('SocialData', x['note'])
            first = self.mcp_tool('social_import_following', {'network': 'x'})
            self.assertEqual((first['needs'], first['page']), ('signin', 'https://x.com/fixture_me/following'))
            urllib.request.urlopen(urllib.request.Request(base + '/handoff/done', data=b'{}', method='POST'))
            done = connect.signin_finish(s.DATA, 'x')
            self.assertEqual(qa_fake_social.BROWSER['last'], {'url': 'https://x.com/fixture_me/following', 'scrolls': 30, 'collect': True})
            self.assertEqual((done['added'], done['total']), (3, 3))  # home, explore and the owner are not accounts
            self.assertEqual(sorted(a['account'] for a in sf.accounts(s.DATA, 'x')), qa_fake_social.X_FOLLOWING['3000000001'])
            self.assertTrue(sf.provider('x', data_dir=s.DATA)[0])
            run = sf.fetch_network(s.DATA, 'x', None)
            self.assertEqual((run['posts'], run['error']), (6, ''))  # gus and hal from home, ivy from her profile
            posts = sf.feed(s.DATA, 'x')['items']
            self.assertEqual({p['account'] for p in posts}, {'fixture_x_gus', 'fixture_x_hal', 'fixture_x_ivy'})  # no stranger
            self.assertTrue(all('read in the signed-in browser' in p['text'] and p['url'].startswith('https://x.com/') for p in posts))
            self.assertEqual(sf.fetch_network(s.DATA, 'x', None)['posts'], 0)  # gentle: no second read within MIN_GAP
            # The Browser app forgot the sign-in (it restarted): the plain way back, not an error page
            with sf.db(s.DATA) as c:
                sf.put(c, 'fetch_state', {})
            qa_fake_social.BROWSER['page'] = None
            self.assertEqual(sf.fetch_network(s.DATA, 'x', None)['error'], xbrowser.SIGN_IN_AGAIN)
            # X refuses its sign-in page to this server: the plain blocked message and the SocialData way instead
            qa_fake_social.BROWSER['blocked'] = {'x.com'}
            r = self.mcp_tool('social_import_following', {'network': 'x'})
            self.assertEqual((r['needs'], r['view_url']), ('blocked', None))
            self.assertIn('blocks sign-in from servers in data centers', r['message'])
            qa_fake_social.BROWSER['blocked'] = set()
        # With a key: SocialData first, exactly as before; the signed-in browser only when SocialData reads nothing
        with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}), patch.object(xpost, 'EMBED', base):
            self.assertEqual({n['id']: n for n in connect.status(s.DATA)['networks']}['x']['path'], 'socialdata')
            with patch.object(xbrowser, 'fetch', side_effect=AssertionError('SocialData works: no browser read')):
                self.assertGreater(sf.fetch_network(s.DATA, 'x', None)['posts'], 0)
            qa_fake_social.BROWSER['page'] = 'https://x.com/fixture_me/following'
            with sf.db(s.DATA) as c:
                sf.put(c, 'fetch_state', {})
                sf.put(c, 'watermarks', {})
                c.execute("DELETE FROM posts WHERE network='x'")
            with patch.object(sf, '_fetch_x_socialdata', side_effect=RuntimeError('Provider HTTP 402')):
                run = sf.fetch_network(s.DATA, 'x', None)
            self.assertEqual(run['posts'], 6)

    def test_x_through_the_owners_twitterapi_app_when_its_switch_is_on(self):
        """wizard-os#1826: with TwitterAPI.io installed and the owner's switch x-twitterapi on, X needs only a username:
        follows and posts come through that app (no SocialData key). Off (the default), nothing changes."""
        import connect
        import xtwitterapi
        connect._MESSENGER.update(at=0.0, value={})
        xtwitterapi._STATUS.update(key=None, at=0.0)
        base = f'http://127.0.0.1:{self.fake.server_port}'
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), base)
        qa_fake_social.TWITTERAPI.update(status='connected', fail=None, calls=[])
        srv = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        oldport, s.PORT = s.PORT, srv.server_port
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        u = f'http://127.0.0.1:{srv.server_port}/wizard-social'
        page = {'Origin': f'http://127.0.0.1:{srv.server_port}', 'Content-Type': 'application/json', 'X-Wizard-Switch': '1'}
        try:
            with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants, 'SOCIALDATA_API_KEY': ''}):
                # Off by default: X is the sign-in path as before, and Social never even asks the TwitterAPI.io app.
                sw = requests.get(u + '/api/switches').json()['switches']
                self.assertEqual([(x['id'], x['on'], x['default'], x['reason'], x['issues']) for x in sw],
                                 [('x-twitterapi', False, False, 'personal-data', ['humanitylabs-org/wizard-os#1826'])])
                self.assertIn('TwitterAPI.io', sw[0]['cloud']['to'])
                self.assertEqual({n['id']: n for n in connect.status(s.DATA)['networks']}['x']['path'], 'signin')
                self.assertFalse(sf.provider('x', data_dir=s.DATA)[0])
                self.assertEqual(qa_fake_social.TWITTERAPI['calls'], [])
                # Only the owner's tap on a page turns it on (no Origin: refused), and the flip is recorded.
                self.assertEqual(requests.post(u + '/api/switches', json={'id': 'x-twitterapi', 'on': True},
                                               headers={'Content-Type': 'application/json', 'X-Wizard-Switch': '1'}).status_code, 403)
                self.assertEqual(requests.post(u + '/api/switches', json={'id': 'x-twitterapi', 'on': True},
                                               headers=dict(page, **{'X-Wizard-Switch': ''})).status_code, 403)
                r = requests.post(u + '/api/switches', json={'id': 'x-twitterapi', 'on': True}, headers=dict(page, **{'Tailscale-User-Login': 'owner@example.com'}))
                self.assertEqual(r.status_code, 200, r.text)
                row = r.json()['switches'][0]
                self.assertEqual((row['on'], row['owner_flip']['by']), (True, 'owner@example.com'))
                # On: the X card works with just a username, through the TwitterAPI.io app.
                x = {n['id']: n for n in connect.status(s.DATA)['networks']}['x']
                self.assertEqual((x['path'], x['group'], x['state']), ('twitterapi', 'ready', 'found'))  # Messenger knows @fixture_me
                self.assertIn('TwitterAPI.io', x['note'])
                self.assertTrue(sf.provider('x', data_dir=s.DATA)[0])
                with patch.object(s, 'imported', side_effect=lambda out: out):
                    out = self.mcp_tool('social_import_following', {'network': 'x', 'username': 'fixture_me'})
                self.assertEqual((out['added'], out['via']), (3, 'follows of @fixture_me'))
                self.assertEqual(sorted(a['account'] for a in sf.accounts(s.DATA, 'x')), qa_fake_social.X_FOLLOWING['3000000001'])
                run = sf.fetch_network(s.DATA, 'x', None)
                self.assertEqual((run['posts'], run['error']), (6, ''))
                posts = sf.feed(s.DATA, 'x')['items']
                self.assertTrue(all('via TwitterAPI.io' in p['text'] and p['avatar'].startswith('https://') for p in posts))
                self.assertEqual(sum(len(p['media']) for p in posts), 3)
                calls = qa_fake_social.TWITTERAPI['calls']
                self.assertTrue(all(c[2] == qa_fake_social.TWITTERAPI_GRANT for c in calls))
                search = [c[1] for c in calls if c[0] == '/api/x-search']
                self.assertEqual(len(search), 1)  # one search for up to 8 follows, not one call per account
                self.assertRegex(search[0]['query'], r'^\(from:fixture_x_\w+ OR from:fixture_x_\w+ OR from:fixture_x_\w+\) .* since_time:\d{10}$')
                # TwitterAPI.io failing with no SocialData key: the plain error, never a silent empty feed.
                with sf.db(s.DATA) as c:
                    sf.put(c, 'watermarks', {})
                qa_fake_social.TWITTERAPI['fail'] = (402, 'Your TwitterAPI.io credit has run out.')
                self.assertIn('credit has run out', sf.fetch_network(s.DATA, 'x', None)['error'])
            # SocialData stays the fallback: with a key, a failing TwitterAPI.io falls back to SocialData.
            with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}):
                with sf.db(s.DATA) as c:
                    sf.put(c, 'watermarks', {})
                    c.execute("DELETE FROM posts WHERE network='x'")
                run = sf.fetch_network(s.DATA, 'x', None)
                self.assertEqual(run['error'], '')
                self.assertTrue(run['posts'] > 0 and not any('via TwitterAPI.io' in p['text'] for p in sf.feed(s.DATA, 'x')['items']))
                # The TwitterAPI.io app without a working key: the card is as before (SocialData).
                qa_fake_social.TWITTERAPI.update(status='not_connected', fail=None)
                xtwitterapi._STATUS.update(key=None, at=0.0)
                self.assertEqual({n['id']: n for n in connect.status(s.DATA)['networks']}['x']['path'], 'socialdata')
            # Off again: back to exactly the old paths.
            self.assertEqual(requests.post(u + '/api/switches', json={'id': 'x-twitterapi', 'on': False}, headers=page).json()['switches'][0]['on'], False)
            self.assertFalse(sf.switch_on(s.DATA, 'x-twitterapi'))
        finally:
            srv.shutdown()
            s.PORT = oldport
            qa_fake_social.TWITTERAPI.update(status='connected', fail=None, calls=[])

    def test_x_post_links_and_their_time(self):
        import xbrowser
        links = [{'href': 'https://x.com/Gus/status/1866000000000000000'}, {'href': 'https://x.com/gus/status/1866000000000000000/photo/1'},
                 {'href': 'https://twitter.com/hal/status/20'}, {'href': 'https://x.com/gus/status/1866000000000000000'}, 'odd', {}]
        self.assertEqual(xbrowser.post_links(links), [('gus', '1866000000000000000'), ('hal', '20')])
        self.assertEqual(xbrowser.posted_at('1866000000000000000').year, 2024)
        self.assertIsNone(xbrowser.posted_at('20'))
        state = {}
        follows = [{'account': a} for a in ('c', 'a', 'b', 'd')]
        self.assertEqual([u for u, _ in xbrowser.pages(follows, state)], ['https://x.com/home', 'https://x.com/a', 'https://x.com/b', 'https://x.com/c'])
        self.assertEqual([u for u, _ in xbrowser.pages(follows, state)][1:], ['https://x.com/d', 'https://x.com/a', 'https://x.com/b'])

    def test_blocked_page_detection(self):
        import connect
        self.assertFalse(connect._blocked_page({}))  # an empty or odd reader reply never blocks a sign-in
        self.assertFalse(connect._blocked_page({'title': 'Help', 'text': 'Access denied? Too many requests? Read on.'}))
        self.assertTrue(connect._blocked_page({'title': 'www.instagram.com', 'text': qa_fake_social.CHROME_429 % 'www.instagram.com'}))
        self.assertTrue(connect._blocked_page({'title': 'Instagram', 'text': 'Please wait a few minutes before you try again.'}))
        self.assertFalse(connect._blocked_page({'title': 'Login • Instagram', 'text': 'Log in\nPhone number, username or email'}))
        self.assertFalse(connect._blocked_page({'title': 'Following', 'text': 'Following', 'links': [{'href': 'https://www.instagram.com/a/'}]}))
        # Reddit's own block page for data-center addresses (wizard-os#1816)
        self.assertTrue(connect._blocked_page({'title': 'Blocked', 'text': "You've been blocked by network security.\nTo continue, log in"}))

    def test_connect_groups_say_what_each_network_needs_and_grey_out_signin_without_a_handoff(self):
        """wizard-os#1816: what works right away comes first, each card says its need before the tap, and with a Browser
        app that has no sign-in handoff (the one older WizardOS releases preinstall) no sign-in is offered: greyed, with
        the way that works instead, for the screen and the agent alike."""
        import connect
        connect._MESSENGER.update(at=0.0, value={})
        base = f'http://127.0.0.1:{self.fake.server_port}'
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), base)
        doc = json.loads(Path(grants).read_text())
        for k in ('outgoing', 'provider_endpoints'):
            doc[k].pop('browser', None)
        old = Path(self.tmp.name) / 'old-browser.json'
        old.write_text(json.dumps(doc))
        qa_fake_social.BROWSER.update(session=None, done=False, page=None, reads=0, checks=0, blocked=set())
        env = {'WIZARD_GRANTS_FILE': str(old), 'SOCIALDATA_API_KEY': '', 'APIFY_TOKEN': ''}
        with patch.dict(os.environ, env), patch.object(s, 'imported', side_effect=lambda out: out):
            st = connect.status(s.DATA)
            self.assertFalse(st['handoff'])
            g = {n['id']: (n['group'], n['state']) for n in st['networks']}
            self.assertEqual(g, {'youtube': ('ready', 'connect'), 'bluesky': ('ready', 'connect'), 'mastodon': ('ready', 'connect'),
                                 'x': ('step', 'connect'), 'instagram': ('unavailable', 'unavailable'),
                                 'tiktok': ('unavailable', 'unavailable'), 'reddit': ('unavailable', 'unavailable')})
            n = {x['id']: x for x in st['networks']}
            self.assertEqual(n['youtube']['label'], 'Connect · allow once')
            self.assertIn('username', n['bluesky']['note'])
            self.assertIn('download file', n['instagram']['note'])
            self.assertIn('paid Apify key', n['instagram']['note'])  # said before the tap, not after the import
            self.assertIn('subreddits', n['reddit']['note'])
            self.assertIn('SocialData key (paid)', n['x']['note'])
            r = self.mcp_tool('social_import_following', {'network': 'instagram'})
            self.assertEqual((r['needs'], r['handoff_url']), ('unavailable', None))
            self.assertIn('download file', r['message'])
            self.assertIn('Do not send a sign-in link', self.mcp_tool('social_signin_link', {'network': 'reddit'})['next'])
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'x'})['needs'], 'unavailable')
            self.assertEqual(qa_fake_social.BROWSER['checks'], 0)
            # The screen: groups in order, greyed tiles open the way that works, the first import opens the feed
            after = [dict(x, state='connected', group='connected', fetches=True) if x['id'] == 'mastodon' else x for x in st['networks']]
            case = {'networks': st['networks'], 'handoff': False, 'taps': ['instagram', 'mastodon'], 'after': after,
                    'imports': {'mastodon': {'network': 'mastodon', 'added': 2, 'kept': 0, 'total': 2}}}
            run = subprocess.run(['node', str(Path(__file__).with_name('test_connect_screen.mjs'))], input=json.dumps(case),
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            out = json.loads(run.stdout)
            first, ig, masto = out['steps']
            self.assertEqual(first['groups'], ['ready', 'step', 'unavailable'])
            self.assertEqual(first['order'], ['youtube', 'bluesky', 'mastodon', 'x', 'instagram', 'tiktok', 'reddit'])
            self.assertEqual(first['greyed'], ['instagram', 'tiktok', 'reddit'])
            self.assertIn('Ready now', first['text'])
            self.assertIn('Not on this Wizard', first['text'])
            self.assertEqual((ig['more'], ig['fed']), (True, 0))  # its download file steps, no import, no sign-in sheet
            self.assertNotIn('connect/import instagram', out['asked'])
            self.assertEqual(masto['fed'], 1)  # the first network that brings posts: the feed opens by itself
            self.assertEqual(masto['groups'][0], 'connected')
            self.assertEqual(out['toasts'], ['2 added · 2 in Mastodon'])
        # The Browser app with the handoff: sign-in needs one step, YouTube asks its Allow on the card
        with patch.dict(os.environ, dict(env, WIZARD_GRANTS_FILE=grants)):
            with sf.db(s.DATA) as c:
                sf.put(c, 'youtube_needs', 'allow')
            st = connect.status(s.DATA)
            self.assertTrue(st['handoff'])
            n = {x['id']: x for x in st['networks']}
            self.assertEqual({k: v['group'] for k, v in n.items() if v['group'] == 'step'},
                             {'instagram': 'step', 'tiktok': 'step', 'x': 'step', 'reddit': 'step'})
            self.assertIn('sign-in', n['tiktok']['note'])
            self.assertEqual((n['youtube']['label'], n['youtube']['group']), ('Allow YouTube', 'ready'))
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'reddit'})['needs'], 'signin')
            self.assertEqual(self.mcp_tool('social_import_following', {'network': 'bluesky', 'username': 'me.bsky.social'})['added'], 2)
            self.assertEqual({x['id']: x['group'] for x in connect.status(s.DATA)['networks']}['bluesky'], 'connected')

    def test_connect_status_names_the_shell_for_opening_the_google_app(self):
        """wizard-social#17: on a box that gives this app its own https://<box>:<port>, the Google app is not at
        ../wizard-google/; the screen opens it through the shell, which wam lists first in WIZARD_TRUSTED_ORIGINS."""
        with patch.dict(os.environ, {'WIZARD_TRUSTED_ORIGINS': 'https://box.example.ts.net:8443,https://box.example.ts.net:9297,http://127.0.0.1:9297'}):
            self.assertEqual(s.shell_origin(), 'https://box.example.ts.net:8443')
        with patch.dict(os.environ, {'WIZARD_TRUSTED_ORIGINS': 'http://127.0.0.1:9297'}):
            self.assertIsNone(s.shell_origin())  # no https shell: the screen keeps ../wizard-google/
        with patch.dict(os.environ, {'WIZARD_TRUSTED_ORIGINS': ''}):
            self.assertIsNone(s.shell_origin())

    def test_x_post_opens_from_its_link_free_with_paid_replies_only_on_request(self):
        """wizard-social#39: an X link opens that one post from X's free embed (no key), cached; replies come from
        SocialData only when asked for (paged); a post the embed lacks falls back to SocialData, else a plain message."""
        import xpost
        f = f'http://127.0.0.1:{self.fake.server_port}'
        fx, gone = qa_fake_social.X_FX_POST, '1999999999999999999'
        srv = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        u = f'http://127.0.0.1:{srv.server_port}/wizard-social'
        qa_fake_social.CALLS.clear()
        try:
            with patch.object(xpost, 'EMBED', f), patch.dict(os.environ, {'SOCIALDATA_API_KEY': ''}):
                for link in ('https://x.com/jack/status/20', 'https://twitter.com/jack/status/20?s=20', 'https://mobile.twitter.com/jack/status/20/photo/1'):
                    out = requests.get(u + '/api/post', params={'url': link}).json()
                    self.assertTrue(out['found'], link)
                    self.assertEqual((out['post']['text'], out['post']['author'], out['url']), ('just setting up my twttr', 'jack', 'https://x.com/jack/status/20'))
                    self.assertEqual(out['replies'], {'count': 19255, 'available': False, 'note': out['replies']['note']})
                free = out
                self.assertEqual(qa_fake_social.CALLS, ['/tweet-result?id=20'])  # cached: one read for three taps
                self.assertTrue((s.DATA / 'xposts' / '20.json').exists())
                r = requests.get(u + '/api/post/replies', params={'url': 'https://x.com/jack/status/20'})
                self.assertEqual(r.status_code, 400)
                self.assertIn('SocialData', r.json()['error'])
                out = requests.get(u + '/api/post', params={'url': f'https://x.com/fixture_poster/status/{fx}'}).json()['post']
                self.assertEqual(out['text'], 'Fixture post with a photo, quoting a friend.')
                self.assertEqual([m['type'] for m in out['media']], ['image'])
                self.assertEqual((out['quoted']['author'], out['quoted']['text']), ('fixture_friend', 'The quoted fixture post.'))
                missing = requests.get(u + '/api/post', params={'url': f'https://x.com/someone/status/{gone}'}).json()
                self.assertEqual((missing['found'], missing['url']), (False, f'https://x.com/someone/status/{gone}'))
                self.assertIn('deleted', missing['message'])
                self.assertEqual(requests.get(u + '/api/post', params={'url': 'https://example.com/a'}).status_code, 400)
                self.assertFalse(any(c.startswith('/twitter/') for c in qa_fake_social.CALLS))  # nothing paid without a key
            with patch.object(xpost, 'EMBED', f):
                self.assertTrue(requests.get(u + '/api/post', params={'url': f'https://x.com/a/status/{fx}'}).json()['replies']['available'])
                self.assertFalse(any(c.startswith('/twitter/') for c in qa_fake_social.CALLS))  # opening stays free
                page = requests.get(u + '/api/post/replies', params={'url': f'https://x.com/a/status/{fx}'}).json()
                self.assertEqual(([x['author'] for x in page['replies']], page['next_cursor']), (['fixture_replier1', 'fixture_replier2'], '1'))
                page = requests.get(u + '/api/post/replies', params={'url': f'https://x.com/a/status/{fx}', 'cursor': '1'}).json()
                self.assertEqual(([x['author'] for x in page['replies']], page['next_cursor']), (['fixture_replier3'], None))
                private = self.mcp_tool('social_post_get', {'url': f'https://x.com/fixture_private/status/{qa_fake_social.X_FX_PRIVATE}'})
                self.assertEqual((private['found'], private['source'], private['post']['text']), (True, 'socialdata', 'A fixture post only SocialData can read.'))
                agent = self.mcp_tool('social_post_get', {'url': f'https://x.com/a/status/{fx}', 'replies': True})
                self.assertEqual((agent['post']['id'], len(agent['replies']['items']), agent['replies']['next_cursor']), (f'x:{fx}', 2, '1'))
                self.assertFalse(self.mcp_tool('social_post_get', {'url': gone})['found'])
                link = f'https://x.com/fixture_poster/status/{fx}'
                keyed = requests.get(u + '/api/post', params={'url': link}).json()
                p1 = requests.get(u + '/api/post/replies', params={'url': link}).json()
                p2 = requests.get(u + '/api/post/replies', params={'url': link, 'cursor': '1'}).json()
            from urllib.parse import quote
            enc = 'post/replies?url=' + quote(link, safe='')
            cases = {'free': {'url': 'https://x.com/jack/status/20', 'answers': {'post': free}},
                     'keyed': {'url': link, 'answers': {'post': keyed, enc: p1, enc + '&cursor=1': p2}, 'taps': ['replies', 'replies-more']},
                     'gone': {'url': f'https://x.com/someone/status/{gone}', 'answers': {'post': missing}},
                     'not_x': {'url': 'https://example.com/a', 'answers': {'post': {'error': 'Send a link to one X post, like https://x.com/jack/status/20'}}}}
            run = subprocess.run(['node', str(Path(__file__).with_name('test_post_view.mjs'))], input=json.dumps(cases),
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            view = json.loads(run.stdout)
            first = view['free']['steps'][0]
            for want in ('just setting up my twttr', '@jack', 'Open in X', 'See replies on X'):
                self.assertIn(want, first['text'])
            self.assertIn('href="https://x.com/jack/status/20"', first['html'])
            self.assertNotIn('Show replies', first['text'])
            self.assertEqual(view['free']['asked'], ['post?url=https%3A%2F%2Fx.com%2Fjack%2Fstatus%2F20'])  # opening asks for no replies
            k0, k1, k2 = view['keyed']['steps']
            self.assertIn('Show replies (3)', k0['text'])
            self.assertNotIn('Fixture reply', k0['text'])
            self.assertIn('Fixture reply 2.', k1['text'])
            self.assertIn('More replies', k1['text'])
            self.assertIn('Fixture reply 3.', k2['text'])
            self.assertNotIn('More replies', k2['text'])
            self.assertIn('Post not available', view['gone']['steps'][0]['text'])
            self.assertIn(f'href="https://x.com/someone/status/{gone}"', view['gone']['steps'][0]['html'])
            self.assertIn('Send a link to one X post', view['not_x']['steps'][0]['text'])
            self.assertNotIn('Open in X', view['not_x']['steps'][0]['text'])
            html = requests.get(u + '/?post=https://x.com/jack/status/20')
            self.assertEqual(html.status_code, 200)
            self.assertIn('app.js', html.text)
        finally:
            srv.shutdown()

    def test_signin_viewer_is_served_under_social_own_address(self):
        """wizard-social#17: an owner gateway that allowlists /browser/ answered the Browser app's own link with
        "Box-only API"; Wizard Social passes only /handoff/ through to the Browser app (page, Done, websocket)."""
        import socket
        base = f'http://127.0.0.1:{self.fake.server_port}'
        grants = qa_fake_social.grants(str(Path(self.tmp.name) / 'grants.json'), base)
        srv = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        oldport, s.PORT = s.PORT, srv.server_port
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        u = f'http://127.0.0.1:{srv.server_port}/wizard-social'
        qa_fake_social.BROWSER.update(session=None, done=False, page='https://www.instagram.com/x/following/', reads=0)
        try:
            with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': grants}):
                page = requests.get(u + '/handoff/')
                self.assertEqual(page.status_code, 200)
                self.assertIn('Done, give it back', page.text)
                self.assertEqual(requests.post(u + '/handoff/done', data=b'{}').json(), {'ok': True, 'owner_done': True})
                self.assertTrue(qa_fake_social.BROWSER['done'])
                for bad in ('/handoff/../consumer/v1/handoff', '/handoff//json', '/handoffx', '/handoff/%2e%2e/json'):
                    with socket.create_connection(('127.0.0.1', srv.server_port)) as c:  # raw: no client-side path cleanup
                        c.sendall(f'GET /wizard-social{bad} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n'.encode())
                        self.assertIn(b' 404 ', c.recv(4096).split(b'\r\n')[0] + b' ', bad)
                # The websocket upgrade passes through (the fake answers it as a plain 404; the request reached it)
                with socket.create_connection(('127.0.0.1', srv.server_port)) as c:
                    c.sendall(b'GET /wizard-social/handoff/websockify HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\n'
                              b'Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n')
                    self.assertTrue(c.recv(4096).startswith(b'HTTP/1.'))
            with patch.dict(os.environ, {'WIZARD_GRANTS_FILE': str(Path(self.tmp.name) / 'none.json')}):
                self.assertEqual(requests.get(u + '/handoff/').status_code, 404)  # no Browser app on this Wizard
        finally:
            s.PORT = oldport
            srv.shutdown()

    def test_instagram_download_import_merges_without_duplicates(self):
        first = self.upload('instagram-download.zip')
        self.assertEqual((first['added'], first['total']), (3, 3))
        self.assertEqual(sorted(a['handle'] for a in sf.accounts(s.DATA, 'instagram')), qa_fake_social.IG_ACCOUNTS)
        again = self.upload('instagram-download.zip')
        self.assertEqual((again['added'], again['total']), (0, 3))

    def test_tiktok_x_archive_and_paste(self):
        self.assertEqual(self.upload('tiktok-user_data.json')['total'], 3)
        self.assertEqual(sf.import_follows(s.DATA, 'x', upload=(Path(self.samples) / 'x-archive.zip').read_bytes())['added'], 2)
        pasted = sf.import_follows(s.DATA, 'x', text=(Path(self.samples) / 'handles.txt').read_text())
        self.assertEqual(pasted['added'], 3)
        self.assertEqual(sf.import_follows(s.DATA, 'reddit', text='r/python\nhttps://www.reddit.com/r/LocalLLaMA/\nnot a sub!')['added'], 2)
        with self.assertRaises(ValueError):
            sf.import_follows(s.DATA, 'instagram', upload=b'PK\x03\x04broken')

    def test_fetch_rules_and_filtered_out(self):
        self.upload('instagram-download.zip')
        sf.import_follows(s.DATA, 'x', text='@fixture_x_one\nfixture_x_two\nfixture_x_three')
        sf.import_follows(s.DATA, 'youtube', text='@fixturechan')
        sf.import_follows(s.DATA, 'reddit', text='python\nrust')
        sf.import_follows(s.DATA, 'bluesky', handle='me.bsky.social')
        sf.import_follows(s.DATA, 'mastodon', handle='me@fixture.social')
        self.upload('tiktok-user_data.json')
        runs = {r['network']: r for r in sf.tick(s.DATA, s)}
        for n in ('instagram', 'x', 'youtube', 'reddit', 'bluesky', 'mastodon', 'tiktok'):
            self.assertGreater(runs[n]['posts'], 0, n)
            self.assertEqual(runs[n]['error'], '', n)
        d = sf.feed(s.DATA, 'all')
        self.assertEqual(d['switcher'], ['all', 'youtube', 'instagram', 'tiktok', 'x', 'reddit', 'bluesky', 'mastodon'])
        self.assertTrue(any('crypto' in x['text'] for x in d['items']))
        self.assertTrue(all(x['url'].startswith('https://') for x in d['items']))
        yt = sf.feed(s.DATA, 'youtube')['items']
        self.assertTrue(any(x['vertical'] for x in yt) and any(not x['vertical'] for x in yt))
        self.assertEqual(len([x for x in yt if x.get('vertical')]), 3)
        net = {n['id']: n for n in d['networks']}
        self.assertGreater(net['x']['cost_7d_usd'], 0)
        self.assertGreater(net['instagram']['cost_7d_usd'], 0)
        receipts = list((s.DATA / 'receipts').glob('social-x-*.json'))
        self.assertTrue(receipts)
        # The agent sets a rule through MCP: crypto leaves X and All, and is listed with the reason.
        out = s.mcp({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'social_rules_set', 'arguments': {'network': 'x', 'rules': 'no posts about crypto'}}})
        self.assertFalse(out['result']['isError'])
        sf.rank_pending(s.DATA, s, wait=True)
        sf.rank_pending(s.DATA, s, wait=True)
        x = sf.feed(s.DATA, 'x')
        self.assertFalse(any('crypto' in p['text'] for p in x['items']))
        self.assertEqual(x['filtered_total'], 3)
        self.assertIn('no posts about crypto', x['filtered'][0]['reason'])
        every = sf.feed(s.DATA, 'all')
        self.assertFalse(any('crypto' in p['text'] and p['network'] == 'x' for p in every['items']))
        self.assertTrue(any('crypto' in p['text'] and p['network'] == 'instagram' for p in every['items']))
        got = s.mcp({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'social_rules_get', 'arguments': {}}})
        self.assertEqual(got['result']['structuredContent']['rules']['x'], 'no posts about crypto')
        # Turning one account off removes its posts; turning it back on returns them.
        sf.set_account(s.DATA, 'x', 'fixture_x_one', False)
        self.assertFalse(any(p['account'] == 'fixture_x_one' for p in sf.feed(s.DATA, 'x')['items']))
        # Removing a provider key: only that network is Not connected.
        with patch.dict(os.environ, {'APIFY_TOKEN': ''}):
            d = sf.feed(s.DATA, 'all')
            net = {n['id']: n for n in d['networks']}
            self.assertFalse(net['instagram']['connected'])
            self.assertIn('Apify', net['instagram']['not_connected'])
            self.assertNotIn('instagram', d['switcher'])
            self.assertIn('x', d['switcher'])
            self.assertFalse(any(p['network'] in ('instagram', 'tiktok') for p in d['items']))

    def test_x_posts_carry_what_the_card_needs(self):
        """wizard-social#18: an X post reads complete in the feed: author photo, every photo, the quoted post, the reply
        target, and a native repost as the original post (its author, photo and text) with who reposted it."""
        import xpool
        sf.import_follows(s.DATA, 'x', text='fixture_x_one')
        sf.tick(s.DATA, s)
        with patch.dict(os.environ, {'TYPESAFE_API_KEY': ''}):
            items = {p['id']: p for p in sf.feed(s.DATA, 'x')['items']}
        self.assertEqual(len(items), 6)
        rt = items['x:100000000000000008']
        self.assertEqual((rt['author'], rt['author_name'], rt['account']), ('fixture_original', 'Original Author', 'fixture_x_one'))
        self.assertEqual(rt['reposted_by']['author'], 'fixture_x_one')
        self.assertIn('A good map is worth', rt['text'])
        self.assertTrue(rt['avatar'].startswith('https://'))
        self.assertEqual(xpool._avatar({'profile_image_url_https': 'https://pbs.twimg.com/p/a_normal.jpg'}),
                         'https://pbs.twimg.com/p/a_bigger.jpg')  # the larger X photo, not the 48 px one
        self.assertEqual(len(rt['media']), 1)
        quote = next(p for p in items.values() if p.get('quoted'))
        self.assertEqual((quote['quoted']['author'], quote['quoted']['author_name']), ('fixture_quoted', 'Quoted Person'))
        self.assertTrue(quote['quoted']['avatar'] and quote['quoted']['media'] and quote['quoted']['text'])
        self.assertEqual(sorted(p['reply_to']['author'] for p in items.values() if p.get('reply_to')), ['fixture_friend', 'fixture_x_one'])
        self.assertEqual(max(len(p['media']) for p in items.values()), 3)
        self.assertTrue(all(p['avatar'] for p in items.values()))

    @unittest.skipUnless(shutil.which('node'), 'node runs the Connect screen')
    def test_switch_on_youtube_opens_googles_step_wherever_social_is_served(self):
        """wizard-social#24 (James, 14 Dec 2026: "YouTube doesn't work, got stuck here"): on the owner route /social/ the
        Switch on YouTube button opened the Google app's home. Only the shell knows where Google lives, so wherever Social
        is served (an owner route, /wizard-social/, its own port) the button asks the shell for Google AT its step."""
        shell = 'https://box.example.ts.net'
        cases = [{'href': h, 'shell': shell} for h in (shell + '/social/', shell + '/wizard-social/', 'https://box.example.ts.net:8446/')]
        cases.append({'href': 'http://127.0.0.1:9197/wizard-social/', 'shell': None})  # a bare local run: beside it
        run = subprocess.run(['node', str(Path(__file__).with_name('test_connect_link.mjs'))], input=json.dumps(cases),
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        got = json.loads(run.stdout)
        step = shell + '/wizard-os-home/?open=wizard-google&page=%3Fstart%3Dservice%26service%3Dyoutube'
        self.assertEqual([g['step'] for g in got[:3]], [step] * 3)
        self.assertEqual([g['home'] for g in got[:3]], [shell + '/wizard-os-home/?open=wizard-google'] * 3)
        self.assertEqual(got[3]['step'], 'http://127.0.0.1:9197/wizard-google/?start=service&service=youtube')

    @unittest.skipUnless(shutil.which('node'), 'node renders the cards')
    def test_cards_show_avatar_badge_repost_quote_reply_and_thread(self):
        """wizard-social#18: every card has the photo (or initials) with its network's badge, said in words too; a repost,
        a quote and a reply read inline; a long post clamps with Read more; a follow's own thread folds under one card."""
        sf.import_follows(s.DATA, 'x', text='fixture_x_one')
        sf.import_follows(s.DATA, 'reddit', text='python')
        sf.tick(s.DATA, s)
        with patch.dict(os.environ, {'TYPESAFE_API_KEY': ''}):
            items = sf.feed(s.DATA, 'all')['items']
        run = subprocess.run(['node', str(Path(__file__).with_name('test_cards.mjs'))], input=json.dumps(items),
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        cards = {c['id']: c for c in json.loads(run.stdout)}
        self.assertEqual(len(cards), len(items) - 1)  # the thread's second post sits inside the first one
        for c in cards.values():
            self.assertIn('class="social-badge net-', c['html'])
            self.assertRegex(c['html'], r'<span class="wz-sr">on (X|Reddit)</span>')
            self.assertIn('class="social-avatar"', c['html'])
        rt = cards['x:100000000000000008']['html']
        self.assertIn('Fixture X One reposted', rt)
        self.assertIn('Original Author', rt)
        self.assertIn('picsum.photos', rt)  # the original author's photo, not the reposter's
        quote = next(c['html'] for c in cards.values() if 'social-quote' in c['html'])
        self.assertIn('Quoted Person', quote)
        self.assertIn('Markets are a voting machine', quote)
        reply = next(c['html'] for c in cards.values() if 'fixture_friend' in c['html'])
        self.assertIn('Replying to <span class="social-handle">@fixture_friend</span>', reply)
        long = next(c for c in cards.values() if 'build log' in c['html'])
        self.assertIn('social-text clamped', long['html'])
        self.assertIn('Read more', long['html'])
        self.assertEqual(long['thread'], 1)
        self.assertIn('Show thread (2 posts)', long['html'])
        self.assertTrue(any('points' in c['html'] and 'comments' in c['html'] for c in cards.values()))
        self.assertIn('Open on X', rt)

    def test_check_now_shows_as_fetching_while_it_runs(self):
        """The refresh button stays busy while a Check now runs (wizard-social#18 with #17's busy standard)."""
        sf.import_follows(s.DATA, 'reddit', text='python')
        sf.tick(s.DATA, s)
        self.assertEqual(sf.feed(s.DATA, 'reddit')['fetching'], [])
        seen = []
        real = sf._fetch_network
        with patch.object(sf, '_fetch_network', side_effect=lambda *a, **k: (seen.append(sf.feed(s.DATA, 'reddit')['fetching']), real(*a, **k))[1]):
            sf.fetch_now(s.DATA, s, 'reddit')
        self.assertEqual(seen, [['reddit']])
        self.assertEqual(sf.feed(s.DATA, 'reddit')['fetching'], [])

    def test_reddit_listing_has_score_comments_and_self_text(self):
        sf.import_follows(s.DATA, 'reddit', text='python')
        sf.tick(s.DATA, s)
        items = sf.feed(s.DATA, 'reddit')['items']
        self.assertEqual(len(items), 2)
        self.assertTrue(all(isinstance(p['score'], int) and isinstance(p['comments'], int) for p in items))
        self.assertTrue(any(len(p['text']) > 300 for p in items))

    def test_jev_outage_never_hides_posts_and_no_jev_says_so(self):
        sf.import_follows(s.DATA, 'x', text='fixture_x_one')
        sf.tick(s.DATA, s)
        sf.rules_set(s.DATA, 'x', 'no posts about crypto')
        with patch.object(sf, 'score_post', side_effect=RuntimeError('Provider HTTP 503')):
            sf.rank_pending(s.DATA, s, wait=True)
        d = sf.feed(s.DATA, 'x')
        self.assertEqual((d['total'], d['filtered_total'], d['waiting']), (6, 0, 6))  # shown by time, not filtered out
        with sf.db(s.DATA) as c:  # ten minutes later it is asked again
            c.execute("UPDATE scores SET at='2000-01-01T00:00:00Z'")
        sf.rank_pending(s.DATA, s, wait=True)
        d = sf.feed(s.DATA, 'x')
        self.assertEqual((d['total'], d['filtered_total'], d['waiting']), (5, 1, 0))
        with patch.dict(os.environ, {'TYPESAFE_API_KEY': ''}):
            d = sf.feed(s.DATA, 'x')
            self.assertEqual((d['total'], d['filtered_total']), (6, 0))
            self.assertIn('Jev', d['rules_note'])

    def test_x_archive_id_already_followed_by_handle(self):
        sf.import_follows(s.DATA, 'x', text='fixture_x_gus')
        sf.import_follows(s.DATA, 'x', upload=(Path(self.samples) / 'x-archive.zip').read_bytes())
        runs = sf.tick(s.DATA, s)
        self.assertEqual(runs[0]['error'], '')
        self.assertEqual(sorted(a['account'] for a in sf.accounts(s.DATA, 'x')), ['fixture_x_gus', 'fixture_x_hal'])

    def test_apify_run_still_going_is_polled_never_launched_twice(self):
        self.upload('instagram-download.zip')
        calls = []

        def fake(method, url, token, body=None):
            calls.append((method, url.split('/v2/')[1].split('?')[0], token))
            if method == 'POST':
                self.assertIn('maxTotalChargeUsd=0.50', url)
                return {'data': {'id': 'r1', 'status': 'RUNNING'}}
            if 'actor-runs' in url:
                return {'data': {'id': 'r1', 'status': 'SUCCEEDED', 'defaultDatasetId': 'd1', 'usageTotalUsd': 0.03}}
            return qa_fake_social.apify_items('apify~instagram-scraper', {'directUrls': ['https://www.instagram.com/fixture_ig_anna/']})
        with patch.object(safeguards, '_apify_json', side_effect=fake):
            first = sf.fetch_network(s.DATA, 'instagram', s)
            second = sf.fetch_network(s.DATA, 'instagram', s)
        self.assertEqual(first['posts'], 0)
        self.assertEqual((second['posts'], second['cost_usd']), (3, 0.03))
        self.assertEqual([c[0] for c in calls], ['POST', 'GET', 'GET'])
        self.assertTrue(all(c[2] == 'fixture' for c in calls))  # the token goes in the Bearer header, never the URL

    def test_mastodon_private_hosts_are_refused(self):
        with patch.dict(os.environ, {'SOCIAL_MASTODON_BASE': ''}):
            with self.assertRaises(ValueError):
                sf.import_follows(s.DATA, 'mastodon', handle='me@localhost.localdomain')

    def test_not_connected_never_fetches(self):
        sf.import_follows(s.DATA, 'x', text='fixture_x_one')
        with patch.dict(os.environ, {'SOCIALDATA_API_KEY': ''}):
            self.assertEqual(sf.tick(s.DATA, s), [])
            d = sf.feed(s.DATA, 'x')
        self.assertEqual(d['items'], [])
        self.assertEqual(d['switcher'], [])

    def test_watermark_and_interval(self):
        sf.import_follows(s.DATA, 'reddit', text='python')
        self.assertEqual(len(sf.tick(s.DATA, s)), 1)
        self.assertEqual(sf.tick(s.DATA, s), [])  # not due again for 2 h
        with sf.db(s.DATA) as c:
            self.assertTrue(sf.get(c, 'watermarks')['reddit'])
            self.assertGreater(sf.get(c, 'due')['reddit'], time.time() + 7000)
        sf.set_interval(s.DATA, 'reddit', 3600)
        with self.assertRaises(ValueError):
            sf.set_interval(s.DATA, 'reddit', 5)

    def test_wizard_social_network_is_gone_and_its_data_is_kept(self):
        """wizard-social#47: the invite-only network is out of Social; what an older version left on the box stays."""
        import sys
        with sf.db(s.DATA) as c:  # an install that had linked the network: its follow row, a post, its files
            c.execute("INSERT INTO follows VALUES ('wizard-social','*','people you follow','People you follow on Wizard Social','',1,?,'portal','{}')", (sf.stamp(),))
            post = {'id': 'wizard-social:' + 'e' * 40, 'network': 'wizard-social', 'account': '*', 'author': 'Friend',
                    'text': 'Hello from a friend', 'url': 'network/#post/' + 'e' * 64, 'published_at': sf.stamp(), 'kind': 'post'}
            c.execute('INSERT INTO posts VALUES (?,?,?,?,?,?)', (post['id'], 'wizard-social', '*', json.dumps(post), post['published_at'], sf.stamp()))
            sf.put(c, 'view', 'wizard-social')
        for name in ('network.json', 'social-agent.key', 'portal-preferences.json'):
            (s.DATA / name).write_text('{}')
        sf.import_follows(s.DATA, 'reddit', text='python')
        self.assertNotIn('wizard-social', [n['id'] for n in sf.networks(s.DATA)])
        runs = sf.tick(s.DATA, s)
        self.assertEqual([r['network'] for r in runs], ['reddit'])  # never fetched, so no failed run either
        d = sf.feed(s.DATA, 'all')
        self.assertNotIn('wizard-social', d['switcher'])
        self.assertNotIn('Hello from a friend', [x['text'] for x in d['items']])
        self.assertEqual(s.last_view(), 'all')
        for call in (lambda: sf.feed(s.DATA, 'wizard-social'), lambda: sf.rules_set(s.DATA, 'wizard-social', 'friends first'),
                     lambda: sf.import_follows(s.DATA, 'wizard-social', text='me')):
            with self.assertRaisesRegex(ValueError, 'no longer in Social'):
                call()
        self.assertNotIn('wizard-social', sf.rules_get(s.DATA)['rules'])
        refused = s.mcp({'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
                         'params': {'name': 'social_rules_set', 'arguments': {'network': 'wizard-social', 'rules': 'friends first'}}})['result']
        self.assertTrue(refused['isError'])
        self.assertIn('no longer in Social', refused['content'][0]['text'])
        enum = {t['name']: t for t in s.MCP_TOOLS}['social_rules_set']['inputSchema']['properties']['network']['enum']
        self.assertNotIn('wizard-social', enum)
        self.assertNotIn('social_network', sys.modules)  # nothing on the box asks the relay any more
        for name in ('network.json', 'social-agent.key', 'portal-preferences.json'):
            self.assertTrue((s.DATA / name).exists(), name)
        with sf.db(s.DATA) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM posts WHERE network='wizard-social'").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM follows WHERE network='wizard-social'").fetchone()[0], 1)

    def test_spread_at_most_n_in_a_row(self):
        items = [{'network': 'x', 'account': 'a'}] * 5 + [{'network': 'x', 'account': 'b'}] * 2
        out = sf.spread(items, 2)
        self.assertEqual([x['account'] for x in out], ['a', 'a', 'b', 'a', 'a', 'b', 'a'])
        self.assertEqual(sf.max_in_a_row('friends first, at most 3 posts in a row from one account'), 3)

    def test_keys_saved_in_settings_win_and_are_never_sent_back(self):
        with patch.dict(s.INSTALLED, {'APIFY_TOKEN': 'from-install'}):
            s.apply_keys()
            self.assertEqual(os.environ['APIFY_TOKEN'], 'from-install')
            out = s.save_keys({'SOCIALDATA_API_KEY': 'sd-new', 'APIFY_TOKEN': 'ap-new'})
            self.assertEqual(os.environ['SOCIALDATA_API_KEY'], 'sd-new')
            self.assertEqual(os.environ['APIFY_TOKEN'], 'ap-new')
            self.assertNotIn('sd-new', json.dumps(out))
            self.assertEqual({k['id']: k['from'] for k in out['keys']}['APIFY_TOKEN'], 'settings')
            self.assertEqual(oct((s.DATA / 'keys.json').stat().st_mode & 0o777), '0o600')
            s.save_keys({'APIFY_TOKEN': ''})  # removing the saved one falls back to the install form's
            self.assertEqual(os.environ['APIFY_TOKEN'], 'from-install')
            with self.assertRaises(ValueError):
                s.save_keys({'HOME': 'x'})

    def test_move_from_signal_once_with_the_same_counts(self):
        import move_from_signal as mv
        signal = Path(self.tmp.name) / 'signal-data'
        signal.mkdir()
        social, s.DATA = s.DATA, signal  # build a Signal Social-tab folder with the same code Signal ran
        sf.init(signal)
        self.upload('instagram-download.zip')
        sf.import_follows(signal, 'x', text='fixture_x_one\nfixture_x_two\nfixture_x_three')
        sf.import_follows(signal, 'reddit', text='python')
        sf.rules_set(signal, 'x', 'no posts about crypto')
        sf.set_interval(signal, 'reddit', 3600)
        sf.tick(signal, s)
        s.DATA = social
        env = Path(self.tmp.name) / 'app.env'
        env.write_text('SOCIALDATA_API_KEY=sd-signal\nAPIFY_TOKEN="ap-signal"\nOTHER=x\n')
        first = mv.move(signal, social, env)
        self.assertEqual({t: first['wizard_social'][t] for t in ('follows', 'posts', 'runs')},
                         {t: first['signal'][t] for t in ('follows', 'posts', 'runs')})
        self.assertEqual(first['signal']['follows'], 7)
        self.assertEqual(sf.rules_get(social)['rules']['x'], 'no posts about crypto')
        self.assertEqual({n['id']: n['interval_seconds'] for n in sf.networks(social)}['reddit'], 3600)
        self.assertEqual(first['keys_added'], ['APIFY_TOKEN', 'SOCIALDATA_API_KEY'])
        self.assertEqual(json.loads((social / 'keys.json').read_text())['APIFY_TOKEN'], 'ap-signal')
        again = mv.move(signal, social, env, delete_source=True)
        self.assertEqual(again['added'], {'follows': 0, 'posts': 0, 'scores': 0, 'runs': 0})
        self.assertEqual(again['keys_added'], [])
        self.assertEqual(again['wizard_social'], first['wizard_social'])
        self.assertTrue(again['deleted_from_signal'])
        self.assertFalse((signal / 'social-feed.sqlite').exists())
        self.assertFalse(mv.move(signal, social, env)['moved'])  # nothing left to move


    def test_http_routes_work_with_no_switch(self):
        srv = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        port = srv.server_port
        oldport, s.PORT = s.PORT, port
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        u = f'http://127.0.0.1:{port}/wizard-social'
        h = {'Origin': f'http://127.0.0.1:{port}', 'Content-Type': 'application/json'}
        try:
            self.assertTrue(requests.get(u + '/api/social-feed').json()['on'])
            self.assertEqual(requests.get(u + '/social.js').status_code, 200)
            raw = (Path(self.samples) / 'instagram-download.zip').read_bytes()
            r = requests.post(u + '/api/social-feed/upload?network=instagram&name=instagram-download.zip', data=raw,
                              headers={'Origin': h['Origin'], 'Content-Type': 'application/zip'})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()['added'], 3)
            bad = requests.post(u + '/api/social-feed/upload?network=instagram', data=raw, headers={'Origin': 'https://evil.example', 'Content-Type': 'application/zip'})
            self.assertEqual(bad.status_code, 403)
            self.assertEqual(requests.post(u + '/api/social-feed/import', json={'network': 'x', 'text': 'a\nb\nc'}, headers=h).json()['added'], 3)
            r = requests.post(u + '/api/social-feed/rules', json={'network': 'all', 'rules': 'friends first'}, headers=h)
            self.assertEqual(r.json()['rules']['all'], 'friends first')
            d = requests.get(u + '/api/social-feed?network=all').json()
            self.assertTrue(d['on'])
            self.assertEqual({n['id']: n['accounts'] for n in d['networks']}['instagram'], 3)
            self.assertEqual(len(requests.get(u + '/api/social-feed/accounts?network=x').json()['accounts']), 3)
            # the switcher's network is remembered on the box (a sandboxed window may refuse browser storage)
            self.assertEqual(requests.post(u + '/api/social-feed/view', json={'network': 'x'}, headers=h).json()['network'], 'x')
            self.assertEqual(requests.get(u + '/api/social-feed').json()['network'], 'x')
            self.assertEqual(requests.post(u + '/api/social-feed/view', json={'network': 'nope'}, headers=h).status_code, 400)
            # the removed Network screen (wizard-social#47): no relay status, and its old address opens the app
            self.assertEqual(requests.get(u + '/api/network').status_code, 404)
            self.assertEqual(requests.get(u + '/api/network?check=1').status_code, 404)
            self.assertEqual(requests.post(u + '/api/network/check', json={}, headers=h).status_code, 404)
            for old in ('/network', '/network/', '/network/app.js'):
                r = requests.get(u + old, allow_redirects=False)
                self.assertEqual((r.status_code, r.headers.get('Location')), (308, '/wizard-social/'), old)
            self.assertEqual(requests.get(u + '/api/social-feed?network=wizard-social').json()['network'], 'all')
            self.assertEqual([(x['id'], x['on']) for x in requests.get(u + '/api/switches').json()['switches']], [('x-twitterapi', False)])
            sw = {'X-Wizard-Switch': '1', **h}
            self.assertEqual(requests.post(u + '/api/switches', json={'id': 'connect-screen', 'on': False}, headers=sw).status_code, 404)
            self.assertEqual(requests.get(u + '/api/connect').json()['switch'], True)
            self.assertEqual(requests.post(u + '/api/connect/import', json={'network': 'reddit'}, headers=h).json()['needs'], 'unavailable')
            keys = requests.post(u + '/api/settings', json={'keys': {'YOUTUBE_API_KEY': 'yt-key'}}, headers=h).json()
            self.assertNotIn('yt-key', json.dumps(keys))
            self.assertEqual(requests.post(u + '/api/settings', json={'keys': {'YOUTUBE_API_KEY': 'x'}},
                                           headers={'Origin': 'https://evil.example', 'Content-Type': 'application/json'}).status_code, 403)
        finally:
            srv.shutdown()
            s.PORT = oldport

    def test_import_wakes_the_feed_loop_and_its_posts_show_in_seconds(self):
        """wizard-social#10 ask 4: an import starts its fetch at once, not at the loop's next 30-second tick."""
        srv = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        oldport, s.PORT = s.PORT, srv.server_port
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        u = f'http://127.0.0.1:{srv.server_port}/wizard-social'
        h = {'Origin': f'http://127.0.0.1:{srv.server_port}', 'Content-Type': 'application/json'}
        s.WAKE.clear()
        try:
            self.assertEqual(requests.post(u + '/api/social-feed/import', json={'network': 'x', 'text': 'fixture_x_gus'}, headers=h).json()['added'], 1)
            self.assertTrue(s.WAKE.is_set())
            s.WAKE.clear()
            again = requests.post(u + '/api/social-feed/import', json={'network': 'x', 'text': 'fixture_x_gus'}, headers=h).json()
            self.assertEqual(again['added'], 0)
            self.assertFalse(s.WAKE.is_set())  # nothing new: no extra paid fetch
            ticks = []
            with patch.object(s.socialfeed, 'tick', side_effect=lambda *a: ticks.append(time.time())):
                s.WAKE.clear()
                loop = threading.Thread(target=s.feed_loop, daemon=True)
                loop.start()
                time.sleep(0.3)
                self.assertEqual(len(ticks), 1)
                s.WAKE.set()  # what an import does
                time.sleep(0.5)
                self.assertEqual(len(ticks), 2)  # checked now, not 30 s later
                s.STOP.set()
                s.WAKE.set()
                loop.join(5)
                s.STOP.clear()
        finally:
            srv.shutdown()
            s.PORT = oldport

    def test_feed_says_a_fetch_is_running_until_the_imported_posts_are_in(self):
        """wizard-social#10 ask 4: the page keeps refreshing while `fetching` names the network, so new posts show."""
        sf.import_follows(s.DATA, 'bluesky', handle='me.bsky.social')
        d = sf.feed(s.DATA, 'all')
        self.assertEqual((d['fetching'], d['items']), (['bluesky'], []))
        self.assertTrue({n['id']: n for n in d['networks']}['bluesky']['fetching'])
        self.assertEqual(sf.feed(s.DATA, 'bluesky')['fetching'], ['bluesky'])
        self.assertEqual(sf.feed(s.DATA, 'reddit')['fetching'], [])
        sf.tick(s.DATA, s)
        d = sf.feed(s.DATA, 'all')
        self.assertEqual(d['fetching'], [])
        self.assertTrue(d['items'])

    def test_sigil_icon_everywhere_and_no_letter_placeholder(self):
        """wizard-social#10 ask 5: the house `social` sigil (hue 322) is the app icon, favicon and manifest icon."""
        root = Path(s.ROOT).parent
        md = (root / 'wizard.md').read_text()
        self.assertIn('icon: feed/static/icon.png', md)
        static = Path(s.ROOT) / 'static'
        for name in ('icon.png', 'icon-192.png', 'icon-maskable.png', 'favicon.svg', 'favicon-32.png', 'manifest.webmanifest'):
            self.assertIn(name, s.STATIC)
            self.assertTrue((static / name).exists(), name)
        self.assertEqual((static / 'icon.png').read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
        manifest = json.loads((static / 'manifest.webmanifest').read_text())
        self.assertEqual({i['src'] for i in manifest['icons']}, {'icon-192.png', 'icon.png', 'icon-maskable.png'})
        self.assertIn('maskable', [i['purpose'] for i in manifest['icons']])
        self.assertIn('href="favicon.svg"', (static / 'index.html').read_text())
        self.assertIn('fill="oklch(0.79 ', (static / 'favicon.svg').read_text())  # the app colour, hue 322 (palette.tone)
        self.assertIn(' 322)"', (static / 'favicon.svg').read_text())
        for f in (static / 'index.html', root / 'src' / 'icon.svg', root / 'src' / 'app.js'):
            self.assertNotIn('>w.<', f.read_text(), f)


class DisplayNameTests(unittest.TestCase):
    """The app is called Social wherever owners see its name (humanitylabs-org/wizard-os#1675); the app id stays
    wizard-social so installs update in place."""

    def test_app_is_called_social(self):
        root = Path(__file__).resolve().parent.parent
        md = (root / 'wizard.md').read_text()
        self.assertIn('\nid: wizard-social\n', md)
        self.assertIn('\nname: Social\n', md)
        cfg = json.loads((root / 'runtipi/config.json').read_text())
        self.assertEqual((cfg['id'], cfg['name']), ('wizard-social', 'Social'))
        self.assertEqual(json.loads((root / 'feed/static/manifest.webmanifest').read_text())['name'], 'Social')
        self.assertIn('<title>Social</title>', (root / 'feed/static/index.html').read_text())
        app = (root / 'feed/static/app.js').read_text()
        self.assertIn('<h1>Social</h1>', app)
        self.assertNotIn('<h1>Wizard Social</h1>', app)
        self.assertNotIn("network:'Network'", app)  # no Network tab (wizard-social#47)
        self.assertNotIn('Wizard Social', md + cfg['description'] + (root / 'skill/SKILL.md').read_text())


if __name__ == '__main__':
    unittest.main()
