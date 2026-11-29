"""Shared local photo marks and one-use confirmations for a reviewed batch."""
from contextlib import closing
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time

BATCH_SIZE = 24


class PhotoReview:
    def __init__(self, database, native):
        self.database = database
        self.native = native
        self.key = secrets.token_bytes(32)
        self.tickets = {}
        self.lock = threading.RLock()

    def mark_key(self, identifier):
        return hmac.new(self.key, identifier.encode(), hashlib.sha256).hexdigest()

    def request(self, body):
        action = body.get('action')
        if action in ('status', 'connect'):
            return self.native(action, [])
        if action == 'image':
            return self.native(action, [self.identifier(body)])
        if action == 'list':
            page = self.native('list', [str(max(0, int(body.get('offset', 0))))])
            if page.get('state') != 'ready':
                return page
        with self.lock, closing(sqlite3.connect(self.database)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS marks (id TEXT UNIQUE NOT NULL)')
            if action == 'list':
                for row in page['rows']:
                    row['marked'] = bool(db.execute('SELECT 1 FROM marks WHERE id=?', (row['id'],)).fetchone())
                    if row['canDelete']:
                        row['markKey'] = self.mark_key(row['id'])
                page['markedCount'] = self.count(db)
                return page
            if action in ('mark', 'unmark'):
                identifier = self.identifier(body)
                if action == 'mark':
                    if not secrets.compare_digest(self.mark_key(identifier), body.get('markKey', '')):
                        raise ValueError('Reopen this photo before marking it.')
                    db.execute('INSERT OR IGNORE INTO marks VALUES (?)', (identifier,))
                else:
                    db.execute('DELETE FROM marks WHERE id=?', (identifier,))
                if db.total_changes:
                    self.tickets.clear()
                return {'markedCount':self.count(db), 'marked':action=='mark'}
            if action == 'review':
                ids = self.batch(db)
                result = self.native('review', ids) if ids else {'state':'ready','rows':[]}
                if result.get('state') != 'ready':
                    return result
                rows = result['rows']
                if [row['id'] for row in rows] != ids:
                    raise ValueError('Photos returned a different selection. Reopen the review.')
                result['markedCount'] = self.count(db)
                if ids and all(row.get('canDelete') and 'version' in row for row in rows):
                    now = time.monotonic()
                    self.tickets = {k:v for k,v in self.tickets.items() if v[0]>now}
                    if len(self.tickets) >= 32:
                        del self.tickets[next(iter(self.tickets))]
                    ticket = secrets.token_urlsafe(32)
                    self.tickets[ticket] = (now+900, [{'id':r['id'],'version':r['version']} for r in rows])
                    result['confirmation'] = ticket
                return result
            if action == 'delete':
                ticket = self.tickets.pop(body.get('confirmation',''), None)
                if not ticket or ticket[0] <= time.monotonic():
                    raise ValueError('The selection changed or expired. Review it again.')
                expected = [row['id'] for row in ticket[1]]
                # Reserve the queue across processes until Photos answers.
                db.execute('BEGIN IMMEDIATE')
                if self.batch(db) != expected:
                    raise ValueError('The marked photos changed. Review them again.')
                self.tickets.clear()
                result = self.native('delete', ticket[1])
                if result.get('deleted') != expected:
                    raise ValueError(result.get('message') or 'Photos did not confirm deletion. Review the library again.')
                db.executemany('DELETE FROM marks WHERE id=?', [(i,) for i in expected])
                return {'deletedCount':len(expected), 'markedCount':self.count(db)}
            raise ValueError('Unknown Photos request.')

    @staticmethod
    def identifier(body):
        value = body.get('id')
        if not isinstance(value,str) or not 0 < len(value) <= 512 or '\x00' in value:
            raise ValueError('Choose a photo.')
        return value

    @staticmethod
    def count(db):
        return db.execute('SELECT COUNT(*) FROM marks').fetchone()[0]

    @staticmethod
    def batch(db):
        return [row[0] for row in db.execute('SELECT id FROM marks ORDER BY rowid LIMIT ?', (BATCH_SIZE,))]
