from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit, parse_qs

from file_usage import assess
from file_moves import move_empty_folder, move_file
from file_review import FileReview
from media_response import bounds
from inspect_file import inspect_file, PDF_LIMIT


class FileReviewTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.history = {}
        self.review = FileReview(self.home, self.history, 'test')
        for name in ('Desktop','Downloads','Documents'):
            (self.home / name).mkdir()
        self.project = self.home / 'Desktop' / 'Research'
        self.image = self.project / 'assets' / 'sample.png'
        self.image.parent.mkdir(parents=True)
        self.image.write_bytes(b'fixture')
        self.other = self.project.with_name('Research notes')
        self.other.mkdir()

    def test_top_down_kept_and_undo(self):
        roots = self.review.children()
        self.assertEqual([x['title'] for x in roots], ['Downloads','Desktop','Documents'])
        self.assertEqual(len(self.review.seen), 3)
        desktop = roots[1]['id']
        folders = self.review.children(desktop)
        self.assertEqual(sorted(x['title'] for x in folders), ['Research','Research notes'])
        self.assertTrue(all(x['kind'] == 'folder' for x in folders))
        project = 'folder:' + str(self.project)
        assets = self.review.children(project)[0]['id']
        image = self.review.children(assets)[0]
        ticket = parse_qs(urlsplit(image['preview']).query)['ticket'][0]
        with self.assertRaises(ValueError):
            self.review.open_preview(image['id'], 'invalid')
        self.history[project] = {'id':project, 'action':'keep'}
        (self.project / 'new.txt').touch()
        self.assertEqual([x['title'] for x in self.review.children(desktop)], ['Research notes'])
        for operation in (lambda: self.review.children(assets), lambda: self.review.validate(image['id']),
                          lambda: self.review.open_preview(image['id'], ticket)):
            with self.assertRaisesRegex(ValueError,'marked safe'):
                operation()
        restored = FileReview(self.home, self.history, 'new key')
        restored.children()
        self.assertEqual(len(restored.children(desktop)), 1)
        del self.history[project]
        restored.children(desktop)
        self.assertEqual(sorted(x['title'] for x in restored.children(project)), ['assets','new.txt'])

    def test_media_and_exclusions(self):
        self.image.with_name('script.svg').write_text('<svg/>')
        self.image.with_name('linked.png').symlink_to(self.image)
        self.image.with_name('clip.mov').write_bytes(b'video')
        roots = self.review.children()
        self.review.children(roots[1]['id'])
        assets = self.review.children('folder:' + str(self.project))[0]
        rows = {x['title']:x for x in self.review.children(assets['id'])}
        self.assertEqual(rows['clip.mov']['media'], 'video/quicktime')
        self.assertNotIn('preview', rows['script.svg'])
        self.assertNotIn('linked.png', rows)
        image = rows['sample.png']
        ticket = parse_qs(urlsplit(image['preview']).query)['ticket'][0]
        stream, mime, size = self.review.open_preview(image['id'], ticket)
        with stream:
            self.assertEqual((mime, size, stream.read()), ('image/png', 7, b'fixture'))
        self.image.write_bytes(b'changed bytes')
        with self.assertRaises(ValueError):
            self.review.open_preview(image['id'], ticket)

    def test_file_inspection(self):
        note = '<script>example</script> Ω' * 900
        data = note.encode()
        preview = inspect_file(BytesIO(data), {'size':len(data)})
        self.assertEqual(preview['text'], note[:4000])
        self.assertTrue(preview['truncated'])
        self.assertTrue(preview['detected'])
        for content, message in [(b'', 'empty'), (b'\x00\xff', 'unavailable')]:
            info = inspect_file(BytesIO(content), {'size':len(content)})
            self.assertIn(message, info['message'])
        info = inspect_file(BytesIO(b'%PDF-1.7'), {'size':PDF_LIMIT + 1})
        self.assertIn('24 MiB', info['message'])

    def test_inspect_requires_current_file(self):
        item = self.review.describe(self.image)
        with self.assertRaises(ValueError):
            self.review.open_file(item['id'], [])
        with self.review.open_file(item['id'], item['stamp']) as stream:
            self.assertEqual(stream.read(), b'fixture')
        self.history['folder:' + str(self.project)] = {'action':'keep'}
        with self.assertRaisesRegex(ValueError,'marked safe'):
            self.review.open_file(item['id'], item['stamp'])

    def test_reference_evidence(self):
        item = self.review.describe(self.image)
        (self.project/'task.py').write_text('sound = 1\nphoto = "assets/sample.png"')
        (self.image.parent/'list.json').write_text('["unrelated-sample.png"]')
        result = assess(self.review, item)
        self.assertEqual(result['matches'], [{'path':'Desktop/Research/task.py', 'line':2}])
        self.history['file:' + str(self.project/'task.py')] = {'action':'keep'}
        self.assertEqual(assess(self.review, item)['suggestion'], 'Review manually')

    def test_create_destination_folder(self):
        parent = self.image.parent
        identity = self.review.destinations(self.image, str(parent))['identity']
        create = self.review.create_folder
        for invalid in ('', '  ', '..', '/tmp', 'x/y', '.git', 'node_modules'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                create(str(parent), identity, invalid)
        with self.assertRaisesRegex(ValueError, 'changed'):
            create(str(parent), ['0', '0'], 'unexpected')
        self.assertFalse((parent / 'unexpected').exists())
        result = create(str(parent), identity, 'Travel photos')
        child = parent / 'Travel photos'
        self.assertEqual(result, {'name':child.name, 'path':str(child)})
        self.assertTrue(child.is_dir())
        self.assertTrue(self.image.is_file())
        with self.assertRaisesRegex(ValueError, 'already exists'):
            create(str(parent), identity, child.name)
        child_identity = self.review.destinations(self.image, str(child))['identity']
        self.history['folder:' + str(parent)] = {'action':'keep'}
        with self.assertRaisesRegex(ValueError, 'marked safe'):
            create(str(child), child_identity, 'nested')
        self.assertEqual(list(child.iterdir()), [])

    def test_picker_and_move(self):
        item = self.review.describe(self.image)
        folder = self.home/'Documents'
        kept = folder/'protected'
        kept.mkdir()
        self.history['folder:' + str(kept)] = {'action':'keep'}
        options = self.review.destinations(self.image, str(folder))
        self.assertEqual(options['children'], [])
        target = Path(options['destination'])
        target.write_text('already here')
        with self.assertRaises(FileExistsError):
            move_file(self.review,self.image,target,item['stamp'],options['identity'])
        self.assertEqual(target.read_text(), 'already here')
        target.unlink()
        with self.assertRaisesRegex(ValueError, 'changed'):
            move_file(self.review,self.image,target,item['stamp'],['0','0'])
        moved = move_file(self.review,self.image,target,item['stamp'],options['identity'])
        self.assertFalse(self.image.exists())
        move_file(self.review,target,self.image,moved)
        self.assertEqual(self.image.read_bytes(), b'fixture')

    def test_hidden_and_removed_directory(self):
        parent = self.other
        item = self.review.describe(parent)
        secret = parent / '.preferences'
        secret.mkdir()
        listing = self.review.listing(item['id'])
        self.assertEqual(listing['rows'], [])
        self.assertEqual(listing['hidden'], [{'name':'.preferences','kind':'Folder'}])
        self.assertEqual(listing['total'], 1)
        target = self.home / 'backup'
        with self.assertRaisesRegex(ValueError,'completely empty'):
            move_empty_folder(self.review,parent,target,item['stamp'])
        self.assertFalse(target.exists())
        secret.rmdir()
        parent.chmod(0o750)
        backup_stamp = move_empty_folder(self.review,parent,target,item['stamp'])
        self.assertFalse(parent.exists())
        move_empty_folder(self.review,target,parent,backup_stamp)
        self.assertEqual(parent.stat().st_mode & 0o777, 0o750)

    def test_open_and_linked_items_are_locked(self):
        item = self.review.describe(self.image)
        with self.image.open('rb'):
            self.assertTrue(assess(self.review, item)['locked'])
        link = self.image.with_name('resource alias')
        link.symlink_to(self.image)
        self.assertTrue(assess(self.review, item)['matches'][0]['link'])

    def test_byte_ranges(self):
        for header, expected in [('bytes=0-1',(0,1)), ('bytes=1-',(1,6)), ('bytes=-3',(4,6)), ('bytes=2-99',(2,6))]:
            self.assertEqual(bounds(header,7), expected)
        for header in ('bytes=7-', 'bytes=-0','bytes=4-2','bytes=0-1,2-3','invalid'):
            with self.assertRaises(ValueError):
                bounds(header,7)
