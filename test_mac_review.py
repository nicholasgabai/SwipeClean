from pathlib import Path
import plistlib
from tempfile import TemporaryDirectory
import unittest

from file_review import FileReview, stamp
from mac_library import applications
from rename_item import rename_item


class MacReviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.db = {}
        self.review = FileReview(self.home, self.db, 'fixture')
        self.pictures = self.home/'Pictures'
        self.album = self.pictures/'Holiday'
        self.album.mkdir(parents=True)
        self.photo = self.album/'photo.jpeg'
        self.photo.write_bytes(b'fixture')

    def rename(self, path, name):
        item = self.review.describe(path)
        return Path(rename_item(self.review, path, name, item['stamp'], lambda:None))

    def test_new_locations_and_packages(self):
        self.assertEqual([x['title'] for x in self.review.children()], ['Pictures'])
        bundle = self.pictures/'Photos Library.photoslibrary'
        bundle.mkdir()
        (bundle/'originals').mkdir()
        item = self.review.describe(self.pictures)
        self.assertEqual([x['title'] for x in self.review.children(item['id'])], ['Holiday'])
        with self.assertRaises(ValueError):
            self.review.check_location(bundle/'originals', destination=True)
        content = self.home/'Applications/Tools/Inspector.app/Contents'
        content.mkdir(parents=True)
        (content/'Info.plist').write_bytes(plistlib.dumps({'CFBundleShortVersionString':'2.5'}))
        self.assertEqual(applications([self.home/'Applications']),
                         [dict(name='Inspector',version='2.5',path=str(content.parent))])

    def test_undo_folder_with_deferred_item(self):
        key = 'file:'+str(self.photo)
        self.db[key] = {'id':key, 'action':'later','time':1}
        new = self.rename(self.album, 'Trip')
        self.assertEqual((new/self.photo.name).read_bytes(), b'fixture')
        self.assertNotIn(key,self.db)
        renamed = next(r for r in self.db.values() if r['action']=='rename')
        rename_item(self.review, new, self.album.name, renamed['dest_stamp'], lambda:None, renamed['id'])
        self.assertEqual(list(self.db), [key])
        self.assertTrue(self.photo.is_file())

    def test_locks_and_collision(self):
        (self.album/'ref.py').write_text('file="photo.jpeg"')
        with self.assertRaisesRegex(ValueError,'Locked'):
            self.rename(self.photo,'new.jpg')
        with self.assertRaisesRegex(ValueError,'Locked'):
            self.rename(self.album,'Trip')
        (self.album/'ref.py').unlink()
        other = self.album/'other.jpeg'
        other.write_bytes(b'occupied')
        with self.assertRaises(FileExistsError):
            self.rename(self.photo,other.name)
        self.assertEqual(other.read_bytes(),b'occupied')
        with self.assertRaises(ValueError):
            self.rename(self.pictures,'Changed')
        with self.assertRaises(ValueError):
            self.rename(self.photo,'../elsewhere')
        new = self.rename(self.photo,'renamed.jpeg')
        self.assertEqual(new.read_bytes(),b'fixture')
        row = next(iter(self.db.values()))
        rename_item(self.review,new,self.photo.name,row['dest_stamp'],lambda:None,row['id'])
        self.assertTrue(self.photo.exists())

    def test_rename_large_media_folder(self):
        album = self.pictures/'Collection'
        album.mkdir()
        for n in range(520):
            (album / f'{n}.jpeg').touch()
        new = self.rename(album, 'Renamed collection')
        self.assertEqual(len(list(new.iterdir())), 520)

    def test_rollback_on_history_write_failure(self):
        def fail():
            raise OSError('disk full')
        with self.assertRaisesRegex(OSError,'disk full'):
            rename_item(self.review,self.photo,'new.jpeg',stamp(self.photo.stat()),fail)
        self.assertTrue(self.photo.exists())
        self.assertEqual(self.db,{})
