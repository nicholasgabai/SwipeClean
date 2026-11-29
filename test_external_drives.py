from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from external_drives import ExternalDrives
from file_review import FileReview


class ExternalDriveTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.drive = self.home / 'Portable disk'
        self.drive.mkdir()
        self.mounts = {self.drive: 'first-volume'}
        self.browser = ExternalDrives(self.home, 'test-key', self.mounts.copy)

    def test_browse_preview_and_library_boundary(self):
        album = self.drive / 'Album'
        album.mkdir()
        pic = album / 'sample.jpg'
        pic.write_bytes(b'image fixture')
        (self.drive / 'Archived.photoslibrary').mkdir()
        (self.drive / 'Shortcut').symlink_to(self.home)
        (self.drive / '.hidden').touch()
        root, = self.browser.page('', 0)['rows']
        self.browser.page_size = 1
        page = self.browser.page(root['id'], 0)
        folder, = page['rows']
        self.assertEqual(folder['title'], 'Album')
        second = self.browser.page(root['id'], page['next'])
        self.assertIsNone(second['next'])
        self.assertEqual(second['rows'], [dict(kind='library', title='Archived.photoslibrary')])
        image, = self.browser.page(folder['id'], 0)['rows']
        stream, mime, _ = self.browser.open_preview(image['id'], self.browser.ticket(image))
        with stream:
            self.assertEqual((stream.read(), mime), (pic.read_bytes(), 'image/jpeg'))
        with self.assertRaises(ValueError):
            self.browser.open_preview(image['id'], 'bad-ticket')
        local = FileReview(self.home, {}, 'test-key')
        with self.assertRaises(ValueError):
            local.validate(image['id'])
        with self.assertRaises(ValueError):
            local.check_location(self.drive, destination=True)

    def test_disconnect_and_same_name_replacement(self):
        original, = self.browser.page('', 0)['rows']
        self.drive.rename(self.drive.with_name('Disconnected'))
        with self.assertRaisesRegex(ValueError, 'disconnected'):
            self.browser.page(original['id'], 0)
        self.drive.mkdir()
        self.mounts[self.drive] = 'second-volume'
        new, = self.browser.page('', 0)['rows']
        self.assertNotEqual(original['id'], new['id'])
        with self.assertRaises(ValueError):
            self.browser.page(original['id'], 0)
        self.mounts.clear()
        self.assertEqual(self.browser.page('', 0)['rows'], [])
