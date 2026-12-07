"""Aceite independente do gerente, HTTP real e cat�logo amostral do reposit�rio.

N�o altera seed, n�o cria cartas/listas competitivas ou pre�os de demonstra��o.
Contas e rascunhos de QA vivem apenas no banco tempor�rio deste teste.
"""
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from app.server import create_server

ROOT = Path(__file__).resolve().parents[1]


class AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = ROOT / 'var' / 'test-tmp'
        scratch.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(dir=scratch)
        cls.db_path = Path(cls.temp.name) / 'acceptance.sqlite3'
        cls.server = create_server(port=0, db_path=cls.db_path, data_dir=ROOT / 'data', web_dir=ROOT / 'web')
        cls.thread = threading.Thread(target=cls.server.serve_forever, kwargs={'poll_interval': .02}, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(2)
        cls.server.service.close()
        cls.temp.cleanup()

    def request(self, method, path, body=None, cookie=None, api=True):
        conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        headers = {'Content-Type': 'application/json'}
        if cookie:
            headers['Cookie'] = cookie
        conn.request(method, ('/api/v1' if api else '') + path,
                     None if body is None else json.dumps(body), headers)
        response = conn.getresponse()
        payload, status, returned = response.read(), response.status, dict(response.getheaders())
        conn.close()
        return status, json.loads(payload) if api else payload.decode('utf-8'), returned

    def account(self, name):
        status, result, headers = self.request('POST', '/auth/register', {
            'username': name, 'password': 'somente-qa-local-2026'})
        self.assertEqual(status, 201, result)
        return headers['Set-Cookie'].split(';')[0]

    def test_real_sample_sources_and_pending_legality_remain_explicit(self):
        status, catalog, _ = self.request('GET', '/catalog')
        self.assertEqual(status, 200)
        self.assertEqual(len(catalog['cards']), 35)
        self.assertGreater(len({c['playableId'] for c in catalog['cards']}), 0)
        self.assertTrue(catalog['coverage'])
        self.assertTrue(catalog['sources'])
        for card in catalog['cards']:
            self.assertEqual(card['legality']['status'], 'unknown')
            self.assertTrue(card['sourceUrl'].startswith('https://'))
            self.assertNotIn('amountCents', card)
        _, decks, _ = self.request('GET', '/decks')
        self.assertEqual([d for d in decks['decks'] if d['origin'] == 'tournament'], [])
        self.assertTrue(decks['coverage'])

    def test_tournament_examples_are_not_bundled_without_permission(self):
        status, listing, _ = self.request('GET', '/deck-examples')
        self.assertEqual(status, 200)
        self.assertEqual(listing['examples'], [])

    def test_shell_and_resources_match_the_frontend_bootstrap(self):
        status, html, headers = self.request('GET', '/', api=False)
        self.assertEqual(status, 200)
        self.assertIn('lang="pt-BR"', html)
        for element_id in ('main', 'notice', 'account', 'auth-dialog', 'auth-form', 'price-dialog',
                           'price-form', 'price-card', 'confirm-dialog', 'confirm-delete'):
            self.assertIn('id="' + element_id + '"', html)
        self.assertIn("script-src 'self'", headers['Content-Security-Policy'])
        for resource in ('/app.js', '/styles.css', '/favicon.svg'):
            status, source, resource_headers = self.request('GET', resource, api=False)
            self.assertEqual(status, 200, resource)
            self.assertTrue(source)
            if resource.endswith('.js'):
                self.assertIn('javascript', resource_headers['Content-Type'])
                self.assertIn('credentials:', source)
                self.assertIn('same-origin', source)

    def test_real_collection_draft_and_unverified_comparison(self):
        cookie = self.account('qa-real-sample')
        print_id = 'sample:twm:135:en:normal'
        status, _, _ = self.request('PUT', '/collection', {'printId': print_id, 'quantity': 3}, cookie)
        self.assertEqual(status, 200)
        items = [{'playableId': 'play:twm-135', 'quantity': 4},
                 {'playableId': 'play:sve-001', 'quantity': 56}]
        payload = {'name': 'Rascunho de aceite - sem alega��o competitiva', 'formatId': 'standard-br',
                   'visibility': 'private', 'items': items}
        status, saved, _ = self.request('POST', '/decks', payload, cookie)
        self.assertEqual(status, 201, saved)
        self.assertFalse(saved['validation']['valid'])
        deck_id = saved['deck']['id']
        for mode in ('preserve', 'dismantle'):
            status, comparison, _ = self.request('POST', '/compare', {'targetDeckId': deck_id, 'mode': mode}, cookie)
            self.assertEqual(status, 200, comparison)
            eevee = next(r for r in comparison['rows'] if r['playableId'] == 'play:twm-135')
            self.assertEqual((eevee['owned'], eevee['excludedOwned'], eevee['available'], eevee['missing']), (0, 3, 0, 4))
            self.assertIsNone(eevee['unitPriceCents'])
            self.assertIsNone(eevee['subtotalCents'])
            self.assertFalse(comparison['summary']['complete'])
            self.assertEqual(comparison['summary']['unpricedCopies'], 60)
        status, rejected, _ = self.request('PUT', '/decks/' + deck_id, dict(payload, visibility='public'), cookie)
        self.assertEqual(status, 422, rejected)
        self.assertIn('validation', rejected['error']['details'])
        self.assertEqual(self.request('GET', '/decks/' + deck_id)[0], 404)
        _, collection, _ = self.request('GET', '/collection', cookie=cookie)
        self.assertEqual(collection['items'][0]['quantity'], 3)
        self.assertEqual(collection['reservations'], [])
        self.request('POST', '/auth/logout', {}, cookie)
        self.assertEqual(self.request('GET', '/collection', cookie=cookie)[0], 401)
        status, _, headers = self.request('POST', '/auth/login', {'username': 'qa-real-sample', 'password': 'somente-qa-local-2026'})
        self.assertEqual(status, 200)
        new_cookie = headers['Set-Cookie'].split(';')[0]
        _, collection, _ = self.request('GET', '/collection', cookie=new_cookie)
        self.assertEqual(collection['items'][0]['quantity'], 3)
        self.assertEqual(self.request('GET', '/decks/' + deck_id, cookie=new_cookie)[0], 200)

    def test_real_import_does_not_guess_finish_or_hide_unknown_legality(self):
        cookie = self.account('qa-import-sample')
        status, ambiguous, _ = self.request('POST', '/decks/import', {'text': '4 Eevee TWM 135'}, cookie)
        self.assertEqual(status, 200)
        self.assertTrue(ambiguous['errors'])
        self.assertEqual(ambiguous['errors'][0]['line'], 1)
        status, result, _ = self.request('POST', '/decks/import', {
            'text': '4 sample:twm:135:en:normal\n56 sample:sve:001:en:normal'}, cookie)
        self.assertEqual(status, 200)
        self.assertEqual(result['errors'], [])
        self.assertEqual(sum(row['quantity'] for row in result['items']), 60)
        self.assertFalse(result['validation']['valid'])
        codes = {e['code'] for e in result['validation']['errors']}
        self.assertIn('LEGALITY_UNVERIFIED', codes)
        self.assertNotIn('DECK_SIZE', codes)
        self.assertNotIn('BASIC_POKEMON_REQUIRED', codes, 'isBasic deve sobreviver � ingest�o do cat�logo real')
        _, decks, _ = self.request('GET', '/decks', cookie=cookie)
        self.assertEqual([d for d in decks['decks'] if d.get('author') == 'qa-import-sample'], [])


if __name__ == '__main__':
    unittest.main()

