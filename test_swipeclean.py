import concurrent.futures
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
from urllib.parse import urlencode
import re
import signal
import socket
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

import lan
import swipeclean

ROOT = Path(__file__).resolve().parent


def request(address, port, path, key=None, data=None):
    headers = {'X-Key': key} if key is not None else {}
    connection = HTTPConnection(address, port, timeout=5)
    try:
        connection.request('POST' if data is not None else 'GET', path,
                           json.dumps(data) if data is not None else None, headers)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


@contextmanager
def running_server(folder, port, *args):
    # Run the real CLI with an isolated home, including review state and scanner inputs.
    bootstrap = ("import pathlib, runpy, sys; "
                 "pathlib.Path.home = classmethod(lambda cls: pathlib.Path(sys.argv_home)); "
                 "sys.argv_home = sys.argv.pop(1); "
                 "runpy.run_path('swipeclean.py', run_name='__main__')")
    proc = subprocess.Popen(['/usr/bin/python3', '-B', '-c', bootstrap, str(Path(folder).resolve()),
                             '--port', str(port), *args], cwd=ROOT,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    ready = threading.Event()
    links = {}

    def read_launch():
        for line in proc.stdout:
            match = re.search(r'http://([\d.]+):\d+/\?key=([\w-]+)', line)
            if match:
                links[match[1]] = match[2]
                if len(links) == (2 if '--lan' in args else 1):
                    ready.set()
        ready.set()

    reader = threading.Thread(target=read_launch, daemon=True)
    reader.start()
    try:
        if not ready.wait(15) or not links or proc.poll() is not None:
            raise RuntimeError('Test launcher did not become ready.')
        yield links
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        reader.join()
        proc.stdout.close()
        errors = proc.stderr.read()
        proc.stderr.close()
        if errors:
            raise AssertionError(errors)


class SwipeCleanTests(unittest.TestCase):
    def test_discovery(self):
        mapping = 'Hardware Port: Ethernet\nDevice: en0\n\nHardware Port: Wi-Fi\nDevice: en8\n'
        with patch('lan.subprocess.check_output', return_value=mapping):
            self.assertEqual(lan.wifi_interface(), 'en8')

    def test_missing_export(self):
        result = subprocess.run([ROOT / 'swipe-clean', '--chat-export', '/path/to/conversations.json'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('--pick-export', result.stderr)

    def test_imports(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / 'conversations.json'
            data.write_text(json.dumps([{'id': 'one', 'title': 'Example'}]))
            self.assertEqual(swipeclean.chats(data)[0]['id'], 'chat:one')
            archive = Path(folder) / 'export.zip'
            with zipfile.ZipFile(archive, 'w') as out:
                out.write(data, 'bundle/conversations-001.json')
                out.writestr('bundle/conversations-002.json', '[{"id":"two"}]')
            self.assertEqual([row['id'] for row in swipeclean.chats(archive)], ['chat:one', 'chat:two'])

    @unittest.skipUnless(os.getenv('SWIPECLEAN_TEST_LAN') == '1', 'requires real Wi-Fi')
    def test_host_and_wifi(self):
        wifi = lan.interface_address(lan.wifi_interface())
        with tempfile.TemporaryDirectory() as folder:
            sample = Path(folder) / 'Downloads' / 'sample.txt'
            sample.parent.mkdir()
            sample.write_text('fixture')
            session = Path(folder) / '.codex' / 'sessions' / 'sample.jsonl'
            session.parent.mkdir(parents=True)
            session.write_text('{}')
            history = Path(folder) / '.swipeclean' / 'review.json'
            history.parent.mkdir()
            history.write_text(json.dumps({'chat:sample': {'id': 'chat:sample', 'action': 'keep'}}))
            with socket.socket() as reserve:
                reserve.bind(('127.0.0.1', 0))
                port = reserve.getsockname()[1]
            with running_server(folder, port) as links:
                self.assertEqual(set(links), {'127.0.0.1'})
                with self.assertRaises(OSError):
                    request(wifi, port, '/')
            with running_server(folder, port, '--lan', '--files-only') as links:
                self.assertEqual(set(links), {wifi, '127.0.0.1'})
                key = links[wifi]
                # Close before completing the request line, as a phone browser may do.
                with socket.create_connection((wifi, port), timeout=5) as abandoned:
                    abandoned.sendall(b'GET /')
                    abandoned.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
                for addr in links:
                    self.assertEqual(request(addr, port, '/')[0], 403)
                    self.assertEqual(request(addr, port, '/?key=wrong')[0], 403)
                    self.assertEqual(request(addr, port, '/api/history', 'wrong')[0], 403)
                    code, page = request(addr, port, '/?key=' + key)
                    self.assertEqual(code, 200)
                    self.assertIn(b'<title>SwipeClean</title>', page)
                    self.assertNotIn(b'>AI chats<', page)
                    self.assertNotIn(b'>Processes<', page)
                self.assertEqual(request(wifi, port, '/api/items?kind=chat', key), (200, b'[]'))
                self.assertEqual(request(wifi, port, '/api/history', key), (200, b'[]'))
                self.assertEqual(request(wifi, port, '/api/processes', key)[0], 404)
                self.assertEqual(request(wifi, port, '/api/undo', key, {'id':'chat:sample'})[0], 404)
                with concurrent.futures.ThreadPoolExecutor(4) as pool:
                    results = pool.map(lambda addr: request(addr, port, '/api/history', key)[0], list(links)*12)
                    self.assertEqual(list(results), [200]*24)
                code, body = request(wifi, port, '/api/items?kind=file', key)
                self.assertEqual(code, 200)
                root = json.loads(body)[0]
                self.assertEqual(root['kind'], 'folder')
                code, body = request(wifi, port, '/api/items?' + urlencode({'parent':root['id']}), key)
                self.assertEqual(code, 200)
                item = json.loads(body)[0]['id']
                self.assertEqual(request(wifi, port, '/api/decide', key, {'id': item, 'action': 'remove'})[0], 200)
                self.assertFalse(sample.exists())
                self.assertEqual(json.loads(request('127.0.0.1', port, '/api/history', key)[1])[0]['id'], item)
            with running_server(folder, port, '--lan', '--files-only') as links:
                self.assertNotEqual(key, links[wifi])
                self.assertEqual(request(wifi, port, '/api/history', key)[0], 403)
                self.assertEqual(request(wifi, port, '/api/undo', links[wifi], {'id': item})[0], 200)
                self.assertEqual(sample.read_text(), 'fixture')
                self.assertIn('chat:sample', json.loads(history.read_text()))


if __name__ == '__main__':
    unittest.main()
