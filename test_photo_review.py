from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from photo_review import BATCH_SIZE, PhotoReview


class FixturePhotos:
    """Test adapter with no access to PhotoKit or to any real photo library."""
    def __init__(self, count=3):
        self.assets = {str(i):dict(id=str(i), name=f'Fixture {i}', version='1', canDelete=True,
                                   thumbnail='data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==',
                                   width=1, height=1) for i in range(count)}
        self.fail = False
        self.calls = []

    def __call__(self, action, args):
        if action == 'list':
            offset = int(args[0])
            return dict(state='ready', rows=[r.copy() for r in list(self.assets.values())[offset:offset+12]],
                        total=len(self.assets), offset=offset)
        if action == 'image':
            return {'image':self.assets[args[0]]['thumbnail']}
        if action == 'review':
            return dict(state='ready', rows=[self.assets.get(i, dict(id=i, name='Unavailable', canDelete=False)).copy() for i in args])
        if action == 'delete':
            self.calls.append(args)
            if self.fail:
                return dict(message='Canceled by the Mac user.')
            if any(not self.assets.get(r['id'],{}).get('canDelete') or self.assets[r['id']]['version'] != r['version'] for r in args):
                return dict(message='Photo changed. Review again.')
            for r in args:
                del self.assets[r['id']]
            return dict(deleted=[r['id'] for r in args])
        return {'state':'ready'}


class PhotoReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'queue.sqlite'
        self.native = FixturePhotos(BATCH_SIZE+2)
        self.queue = PhotoReview(self.path, self.native)

    def call(self, action, **kwargs):
        return self.queue.request(dict(action=action, **kwargs))

    def mark(self, row):
        self.call('mark',id=row['id'],markKey=row['markKey'])

    def test_mark_review_unmark_and_restart(self):
        a,b = self.call('list')['rows'][:2]
        self.mark(a)
        self.mark(a)
        self.mark(b)
        old = self.call('review')['confirmation']
        self.call('unmark',id=b['id'])
        with self.assertRaises(ValueError):
            self.call('delete',confirmation=old)
        self.queue = PhotoReview(self.path,self.native)
        review = self.call('review')
        self.assertEqual([r['id'] for r in review['rows']], [a['id']])
        self.assertFalse(self.native.calls)
        self.assertEqual(self.call('delete',confirmation=review['confirmation'])['deletedCount'], 1)
        self.assertIn(b['id'],self.native.assets)
        with self.assertRaises(ValueError):
            self.call('delete',confirmation=review['confirmation'])

    def test_failures_require_fresh_review(self):
        photo = self.call('list')['rows'][0]
        with self.assertRaises(ValueError):
            self.call('mark',id='other',markKey=photo['markKey'])
        with self.assertRaises(ValueError):
            self.call('delete',ids=[photo['id']])
        self.mark(photo)
        ticket = self.call('review')['confirmation']
        self.native.assets[photo['id']]['version']='2'
        with self.assertRaisesRegex(ValueError,'changed'):
            self.call('delete',confirmation=ticket)
        ticket = self.call('review')['confirmation']
        self.native.fail = True
        with self.assertRaisesRegex(ValueError,'Canceled'):
            self.call('delete',confirmation=ticket)
        self.assertTrue(self.call('list')['rows'][0]['marked'])
        self.native.assets.pop(photo['id'])
        self.assertNotIn('confirmation',self.call('review'))
        self.call('unmark',id=photo['id'])
        self.assertEqual(self.call('review')['rows'],[])

    def test_batch_scope_and_duplicate_submission(self):
        for offset in range(0,len(self.native.assets),12):
            for row in self.call('list',offset=offset)['rows']:
                self.mark(row)
        review = self.call('review')
        self.assertEqual(len(review['rows']),BATCH_SIZE)
        def submit():
            try:
                return self.call('delete',confirmation=review['confirmation'])['deletedCount']
            except ValueError:
                return 0
        with ThreadPoolExecutor(2) as pool:
            results = [pool.submit(submit) for _ in range(2)]
            self.assertEqual(sorted(f.result() for f in results),[0,BATCH_SIZE])
        self.assertEqual(len(self.native.calls),1)
        self.assertEqual(self.call('review')['markedCount'],2)
