import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from external_drives import ExternalDrives
import swipeclean


class DriveEditingTests(unittest.TestCase):
    def test_review_rename_organize_remove_restore(self):
        with TemporaryDirectory() as tmp:
            self.exercise(Path(tmp).resolve())

    def exercise(self, base):
        disk = base/'Portable'
        album = disk/'Album'
        album.mkdir(parents=True)
        file = album/'sample.txt'
        file.write_text('synthetic')
        external = ExternalDrives(base, 'fixture-key', lambda:{disk:'fixture-volume'})
        with patch.object(swipeclean, 'external', external), patch.object(swipeclean, 'STATE', base/'state'), \
                ThreadingHTTPServer(('127.0.0.1',0), swipeclean.Handler) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            scope = ''
            def api(route, data=None, expected_error=False):
                conn = HTTPConnection('127.0.0.1', server.server_port)
                try:
                    conn.request('POST' if data is not None else 'GET', '/api/'+route,
                                 json.dumps(data) if data is not None else None,
                                 {'X-Key':swipeclean.token, 'X-Drive':scope})
                    response = conn.getresponse()
                    payload = json.loads(response.read())
                    if expected_error: self.assertEqual(response.status, 400, payload)
                    else: self.assertLess(response.status, 300, payload)
                    return payload
                finally:
                    conn.close()
            try:
                root, = api('external')['rows']
                self.assertTrue(root['editable'])
                folder, = api('external?'+urlencode({'parent':root['id']}))['rows']
                item, = api('external?'+urlencode({'parent':folder['id']}))['rows']
                editor = api('edit-drive',item)
                scope = editor['scope']
                parent = editor['trail'][-1]
                def listing():
                    return api('folder?'+urlencode({'parent':parent['id']}))['rows']
                # Rename a populated folder directly, preserving its children and history.
                api('rename',dict(parent,name='Renamed album'))
                self.assertEqual((disk/'Renamed album'/'sample.txt').read_bytes(), b'synthetic')
                record, = api('history')
                api('undo',record)
                root_rows = api('folder?'+urlencode({'parent':editor['trail'][0]['id']}))['rows']
                parent, = root_rows
                current, = listing()
                doc = api('text',current)
                api('text',dict(current,version=doc['version'],text='Edited'))
                self.assertEqual(file.read_bytes(),b'Edited')
                api('text',dict(current,version=doc['version'],text='stale'),expected_error=True)
                self.assertEqual(file.read_bytes(),b'Edited')
                current, = listing()
                doc = api('text',current)
                api('text',dict(current,version=doc['version'],text='synthetic'))
                current, = listing()
                self.assertEqual(editor['focus'],current['id'])
                api('rename',dict(current,name='renamed.txt'))
                self.assertTrue((album/'renamed.txt').is_file())
                record, = api('history')
                api('undo',record)
                current, = listing()
                root_dest = api('destinations',dict(current,folder=str(disk)))
                child = api('create-folder',dict(current,folder=str(disk),folder_identity=root_dest['identity'],name='Sorted'))
                dest = api('destinations',dict(current,folder=child['path']))
                api('decide',dict(current,action='organize',destination=child['path'],folder_identity=dest['identity']))
                self.assertEqual((disk/'Sorted'/'sample.txt').read_text(),'synthetic')
                record, = api('history')
                api('undo',record)
                current, = listing()
                api('decide',dict(current,action='remove'))
                self.assertFalse(file.exists())
                record, = api('history')
                self.assertEqual(Path(record['dest']).parent,disk/'.swipeclean-quarantine')
                api('undo',record)
                self.assertEqual(file.read_text(),'synthetic')
                root_rows = api('folder?'+urlencode({'parent':editor['trail'][0]['id']}))['rows']
                empty = next(row for row in root_rows if row['title']=='Sorted')
                api('decide',dict(empty,action='remove'))
                self.assertFalse((disk/'Sorted').exists())
                # Reopen the volume using only its saved local history.
                external.editors.clear()
                record, = api('history')
                api('undo',record)
                self.assertTrue((disk/'Sorted').is_dir())
            finally:
                server.shutdown()
                worker.join()
