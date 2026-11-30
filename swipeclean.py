#!/usr/bin/env python3
import errno, sys, zipfile, argparse, json, os, pathlib, secrets, shutil, subprocess, time, threading, urllib.parse
from http.server import BaseHTTPRequestHandler
from text_editor import edit_text
from rename_item import rename_item
from mac_library import applications, photos
from photo_review import PhotoReview
from inspect_file import inspect_file
from file_review import FileReview, stamp
from external_drives import ExternalDrives
from file_moves import move_file, move_empty_folder
from file_usage import assess, require_unlocked
from media_response import send_media
from compatible_media import VideoPreviews
from lan import check_listener, interface_address, serve, wifi_interface
P=pathlib.Path; HOME=P.home(); STATE=HOME/'.swipeclean'; Q=STATE/'quarantine'; DB=STATE/'review.json'; lock=threading.RLock(); token=secrets.token_urlsafe(24)
db={}
def save():
 t=DB.with_suffix('.tmp'); t.write_text(json.dumps(db,indent=2)); t.replace(DB)
items={}
files = FileReview(HOME, db, token)
external = ExternalDrives(HOME, token)
external_lock = lock
compatible = VideoPreviews()

def preview_source(identifier, scope=None):
 if scope:
  with lock: return external.editor(scope, STATE), lock
 return (external, external_lock) if identifier.startswith('external:') else (files, lock)
photo_review = PhotoReview(STATE/'photo-marks.sqlite3', lambda action, args: photos(STATE/'helpers', action, args))

def chats(path):
 path=P(path).expanduser(); result=[]
 if zipfile.is_zipfile(path):
  with zipfile.ZipFile(path) as z:
   names=[n for n in z.namelist() if P(n).name=='conversations.json' or (P(n).name.startswith('conversations-') and n.endswith('.json'))]
   if not names: raise ValueError('No conversations JSON found in ZIP')
   data=[]
   for n in names:
    chunk=json.loads(z.read(n)); data.extend(chunk if isinstance(chunk,list) else chunk.get('conversations',[]))
 else: data=json.loads(path.read_text())
 if isinstance(data,dict): data=data.get('conversations',[])
 for c in data:
  if not isinstance(c,dict): continue
  cid=str(c.get('id') or c.get('conversation_id') or secrets.token_hex(8)); snippets=[]
  for n in (c.get('mapping') or {}).values():
   m=n.get('message') or {}; parts=(m.get('content') or {}).get('parts',[])
   if (m.get('author') or {}).get('role')=='user': snippets.extend(p for p in parts if isinstance(p,str))
  result.append(dict(id='chat:'+cid,kind='chat',title=c.get('title') or 'Untitled',detail='\n'.join(snippets)[:3500] or str(c.get('summary','')),mtime=c.get('update_time') or c.get('create_time') or 0,size=0))
 return result
def codex():
 result=[]
 for p in (HOME/'.codex'/'sessions').rglob('*.jsonl'):
  if p.is_symlink(): continue
  snippets=[]; cid=str(p); title=p.name
  try:
   with p.open() as f:
    for line in f:
     try: r=json.loads(line); v=r.get('payload',{})
     except ValueError: continue
     if r.get('type')=='event_msg' and v.get('type')=='user_message': snippets.append(str(v.get('message','')))
     if len(snippets)>=4: break
   if snippets: title=snippets[0][:100]
   result.append(dict(id='codex:'+cid,kind='chat',title=title,detail='\n'.join(snippets)[:3500],mtime=p.stat().st_mtime,size=p.stat().st_size))
  except OSError: pass
 return result
HTML = P(__file__).with_name('review.html').read_text(encoding='utf-8')
OTHER_TOOLS = '''<button onclick="showChats()">AI chats</button><button onclick="processes()">Processes</button>'''
OTHER_TOOLS_NOTE = ' Chat decisions are recommendations, not account changes. Processes are read-only.'

class Handler(BaseHTTPRequestHandler):
 files_only=False
 page=HTML.replace('<!--other-tools-->',OTHER_TOOLS).replace('<!--other-tools-note-->',OTHER_TOOLS_NOTE)
 timeout=8
 def handle_one_request(self):
  try:
   super().handle_one_request()
  except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
   # A client can abandon its socket before sending a request or while receiving a reply.
   self.close_connection=True
 def log_message(self,*a): pass
 def send(self,v,status=200,html=False):
  b=(v if html else json.dumps(v)).encode(); self.send_response(status); self.send_header('Content-Type','text/html; charset=utf-8' if html else 'application/json'); self.send_header('Content-Length',str(len(b))); self.send_header('Connection','close'); self.send_header('Cache-Control','no-store'); self.send_header('Referrer-Policy','no-referrer'); self.end_headers(); self.wfile.write(b)
 def do_GET(self): self.handle_req(False)
 def do_HEAD(self):
  if urllib.parse.urlsplit(self.path).path in ('/api/preview','/api/download'):
   self.handle_req(False)
  else:
   self.send_error(405)
 def do_POST(self): self.handle_req(True)
 def handle_req(self,post):
  u=urllib.parse.urlparse(self.path)
  query = urllib.parse.parse_qs(u.query)
  scope = self.headers.get('X-Drive') or query.get('drive',[''])[0]
  if u.path in ('/api/preview','/api/download') and not post:
   try:
    identifier = query.get('id',[''])[0]
    source, source_lock = preview_source(identifier, scope)
    with source_lock:
     ticket = query.get('ticket',[''])[0]
     if u.path=='/api/download':
      item = source.seen.get(identifier)
      if not item or not secrets.compare_digest(source.ticket(item),ticket): raise ValueError('Unavailable file.')
      preview = (source.open_file(identifier,item['stamp']), 'application/octet-stream', item['size'], item['title'])
     else: preview = source.open_preview(identifier, ticket)
     if u.path=='/api/preview' and query.get('compatible') == ['1']:
      preview[0].close()
      preview = compatible.open(ticket)
   except (OSError, ValueError, RuntimeError):
    return self.send({'error':'Preview unavailable. Refresh this folder.'},403)
   try:
    return send_media(self, *preview)
   except (OSError, TimeoutError):
    return
  if u.path=='/' and not post:
   return self.send(self.page,html=True) if secrets.compare_digest(urllib.parse.parse_qs(u.query).get('key',[''])[0],token) else self.send({'error':'Use the private launch URL'},403)
  if not secrets.compare_digest(self.headers.get('X-Key',''),token): return self.send({'error':'Unauthorized'},403)
  try:
   if not post and u.path=='/api/external':
    try:
     with external_lock:
      listing = external.page(query.get('parent',[''])[0], int(query.get('offset',['0'])[0]))
    except PermissionError:
     raise ValueError('Allow Terminal to access removable volumes on your Mac, then refresh this folder.') from None
    return self.send(listing)
   if post:
    length=int(self.headers.get('Content-Length',0))
    if not 0 < length <= (7*1024**2 if u.path=='/api/text' else 100000): raise ValueError('Invalid request size')
    b=json.loads(self.rfile.read(length))
    if u.path=='/api/reveal':
     source, source_lock = preview_source(b['id'], scope)
     with source_lock:
      item = source.validate(b['id'])
      if item['stamp'] != b.get('stamp'): raise ValueError('The file changed. Refresh the folder.')
      subprocess.run(['/usr/bin/open', '-R', item['detail']], check=True, timeout=10)
     return self.send(True)
    if u.path=='/api/edit-drive':
     with lock:
      item = external.validate(b['id'])
      expected = b.get('stamp', [])
      if (item['stamp'][:2] != expected[:2] if item['kind']=='folder' else item['stamp'] != expected):
       raise ValueError('Item changed. Refresh the drive.')
      scope = item['id'].split(':',2)[1]
      editor = external.editor(scope, STATE)
      path = P(item['detail'])
      parent = path if item['kind']=='folder' else path.parent
      paths = [editor.root, *(editor.root.joinpath(*parent.relative_to(editor.root).parts[:n]) for n in range(1,len(parent.relative_to(editor.root).parts)+1))]
      trail = [editor.describe(part) for part in paths]
      if not all(trail): raise ValueError('This folder was already reviewed. Open drive history to undo its decision.')
      focus = editor.describe(path) if item['kind']=='file' else None
      if item['kind']=='file' and not focus: raise ValueError('This file was already reviewed. Open drive history to undo its decision.')
      return self.send(dict(scope=scope,trail=trail,focus=focus['id'] if focus else None))
    if u.path=='/api/photos':
     return self.send(photo_review.request(b))
    if u.path in ('/api/inspect', '/api/compatible'):
     source, source_lock = preview_source(b['id'], scope)
     with source_lock:
      stream = source.open_file(b['id'], b.get('stamp'))
      item = source.seen[b['id']]
     with stream:
      if u.path=='/api/compatible':
       if not item.get('media','').startswith('video/'):
        raise ValueError('Select a video to convert.')
       ticket = source.ticket(item)
       compatible.prepare(stream, item['size'], ticket)
       with source_lock:
        if source.validate(b['id'])['stamp']!=item['stamp']: raise ValueError('Refresh the changed video.')
       return self.send({'preview':'/api/preview?'+urllib.parse.urlencode({'id':item['id'],'ticket':ticket,'compatible':1,'drive':scope or ''})})
      info = inspect_file(stream, item)
      info['download']='/api/download?'+urllib.parse.urlencode({'id':item['id'],'ticket':source.ticket(item),'drive':scope or ''})
     if info.get('media'):
      with source_lock:
       current=source.validate(b['id'])
       if current['stamp']!=item['stamp']: raise ValueError('Refresh this file before previewing it.')
       current['media']=info['media']
       info['preview']='/api/preview?'+urllib.parse.urlencode({'id':current['id'],'ticket':source.ticket(current),'drive':scope or ''})
     return self.send(info)
    if str(b.get('id','')).startswith('external:'):
     return self.send({'error':'External drives are read-only.'},403)
   with lock:
    if scope:
     editor = external.editor(scope, STATE)
     return self.review(u.path, query, b if post else None, editor, editor.history, editor.save, editor.quarantine, True)
    return self.review(u.path, query, b if post else None, files, db, save, Q, False)
  except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
   raise
  except Exception as e: return self.send({'error':str(e)},400)
 def review(self, route, query, b, files, db, save, quarantine, drive):
  if b is not None:
   if route in {'/api/usage', '/api/destinations', '/api/create-folder'}:
    item = files.validate(b['id'])
    if item['kind'] != 'file' or item['stamp'] != b.get('stamp') or db.get(item['id'], {}).get('action') not in (None, 'later'):
     raise ValueError('Refresh this folder before reviewing the file.')
    if route=='/api/usage': return self.send(assess(files, item))
    if route=='/api/create-folder':
     return self.send(files.create_folder(b.get('folder'), b.get('folder_identity'), b.get('name')), 201)
    return self.send(files.destinations(P(item['detail']), b.get('folder')))
   if route=='/api/scan':
    return self.send(True)  # Each folder listing reads the live directory.
   i=b['id']
   is_physical = i.startswith(('file:', 'folder:'))
   if (drive or self.files_only) and not is_physical: return self.send({'error':'File review only'},404)
   if route=='/api/text':
    return self.send(edit_text(files,files.validate(i),b))
   if route=='/api/rename':
    x=files.validate(i)
    expected = b.get('stamp') or []
    if (x['stamp'][:2]!=expected[:2] if x['kind']=='folder' else x['stamp']!=expected): raise ValueError('Refresh before renaming.')
    return self.send(rename_item(files,P(x['detail']),b.get('name'),x['stamp'],save))
   if route=='/api/undo':
    r=db[i]
    if r['action']=='rename':
     return self.send(rename_item(files,P(r['dest']),P(r['original']).name,r['dest_stamp'],save,i))
    if is_physical:
     original = P(r.get('original') or i.partition(':')[2])
     files.check_kept(original.parent if i.startswith('folder:') else original)
    if r.get('dest'):
     src=P(r['dest']); dst=P(r['original']);
     files.check_kept(dst); files.check_kept(src)
     if dst.resolve() != dst or src.resolve() != src: raise ValueError('Move location changed.')
     if dst.exists() or dst.is_symlink(): raise ValueError('Original location occupied')
     if r['action']=='organize': require_unlocked(files, {'detail':str(src)})
     relocate = move_empty_folder if r.get('empty_folder') else move_file
     if not src.exists() or src.is_symlink(): raise ValueError('Moved item unavailable')
     if drive:
      files.check_location(dst.parent, destination=True)
      src.relative_to(files.root)
     else: dst.parent.mkdir(parents=True,exist_ok=True)
     restored_stamp = relocate(files, src, dst, r.get('dest_stamp'))
    del db[i]
    try: save()
    except OSError:
     db[i]=r
     if r.get('dest'): r['dest_stamp']=relocate(files, dst, src, restored_stamp)
     raise
    if r.get('dest'): files.filed.pop(r['dest'], None)
    return self.send(True)
   if route!='/api/decide': raise ValueError('Unknown action')
   x=files.validate(i) if is_physical else items[i]
   a=b['action']; cat=b.get('category','')
   if is_physical and 'stamp' in b and b['stamp'] != x['stamp']:
    raise ValueError('Item changed. Refresh the folder before deciding.')
   if x['kind']=='folder':
    if a not in ('keep','remove'): raise ValueError('Unsupported folder action.')
    if a=='remove' and (P(x['detail']) in files.roots or b.get('stamp')!=x['stamp']):
     raise ValueError('Choose an eligible empty subfolder.')
   if a not in {'keep','remove','later','organize'}: raise ValueError('Invalid action')
   if i in db and db[i]['action']!='later': raise ValueError('Already reviewed')
   r=dict(id=i,action=a,category=cat,time=time.time())
   if a=='organize' and (x['kind']!='file' or not b.get('destination')) and (not cat or len(cat)>80 or not all(c.isalnum() or c in ' -_' for c in cat) or not cat.strip()): raise ValueError('Invalid category')
   relocate = move_file
   if is_physical and a in {'remove','organize'}:
    require_unlocked(files, x)
   if drive:
    if a=='organize' and not b.get('destination'): raise ValueError('Select a destination on this drive.')
    if a=='remove': files.ensure_quarantine()
   if x['kind']=='folder' and a=='remove':
    p=P(x['detail']); dest=quarantine/secrets.token_hex(16)
    relocate=move_empty_folder
    moved_stamp=relocate(files, p, dest, x['stamp'])
    # A future directory created at this path is a new review item.
    i='folder:removed:'+dest.name
    r.update(id=i, dest=str(dest), original=str(p), dest_stamp=moved_stamp, empty_folder=True)
   if x['kind']=='file' and a in {'remove','organize'}:
    p=P(x['detail']); s=p.stat();
    if p.is_symlink() or p.resolve()!=p or stamp(s)!=x['stamp']: raise ValueError('File changed since scan; rescan')
    selected=b.get('destination') if a=='organize' else None
    folder_identity=None
    if selected:
     folder=P(selected)
     files.check_location(folder, destination=True)
     folder_identity=b.get('folder_identity')
     if not isinstance(folder_identity,list) or len(folder_identity)!=2: raise ValueError('Choose the destination folder again.')
     dest=folder/p.name
    else:
     # Support older clients that still send an organization category.
     folder=quarantine if a=='remove' else files.organized/cat
     files.check_kept(folder)
     if folder.resolve()!=folder: raise ValueError('Destination is a symlink')
     if not drive: folder.mkdir(parents=True,exist_ok=True)
     dest=folder/(secrets.token_hex(5)+'-'+p.name)
    moved_stamp=move_file(files, p, dest, x['stamp'], folder_identity)
    r.update(dest=str(dest),original=str(p),dest_stamp=moved_stamp)
   prior=db.get(i)
   db[i]=r
   try: save()
   except OSError:
    if prior is None: del db[i]
    else: db[i]=prior
    if r.get('dest'): relocate(files, dest, p, moved_stamp)
    raise
   if a=='organize' and r.get('dest'): files.filed[str(dest)]=moved_stamp
   return self.send({'deferred':r['time']} if a=='later' else True)
  if route=='/api/applications': return self.send(applications([P('/Applications'), P('/System/Applications'), HOME/'Applications']))
  if route=='/api/folder':
   parent=query.get('parent',[''])[0]
   listing=files.listing(parent)
   if parent and not listing['total'] and not listing['root']:
    listing['usage']=assess(files, files.seen[parent])
   return self.send(listing)
  if route=='/api/items':
   if query.get('kind',['file'])[0]=='file':
    return self.send(files.children(query.get('parent',[''])[0]))
   return self.send([dict(x,deferred=db.get(i,{}).get('time',0)) for i,x in items.items() if x['kind']=='chat' and (i not in db or db[i]['action']=='later')])
  if route=='/api/history': return self.send([row for i,row in db.items() if not self.files_only or i.startswith(('file:', 'folder:'))])
  if route=='/api/processes' and not self.files_only: return self.send(subprocess.check_output(['ps','-Ao','pid,pcpu,pmem,comm','-r'],text=True)[:18000])
  return self.send({'error':'Unknown endpoint'},404)
def main():
    parser = argparse.ArgumentParser(description='Review local files and conversations.')
    parser.add_argument('--lan', action='store_true', help='also listen on private Wi-Fi')
    parser.add_argument('--interface', help='select a LAN device explicitly (requires --lan)')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--files-only', action='store_true', help='review computer files only')
    parser.add_argument('--chat-export', type=P, help='ChatGPT export ZIP or conversations JSON')
    parser.add_argument('--pick-export', action='store_true', help='choose the export in Finder')
    parser.add_argument('--diagnose', action='store_true', help='check a running listener without a key')
    parser.add_argument('--threaded', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Port must be between 1 and 65535.')
    if args.interface and not args.lan:
        parser.error('--interface requires --lan.')
    if args.files_only and (args.pick_export or args.chat_export):
        parser.error('--files-only cannot be combined with an export option.')
    if args.pick_export and args.chat_export:
        parser.error('Choose one of --pick-export and --chat-export.')
    print(f'Python {sys.version.split()[0]} ({sys.executable})', flush=True)
    try:
        addresses = ['127.0.0.1']
        interface = None
        if args.lan:
            interface = args.interface or wifi_interface()
            addresses.append(interface_address(interface))
        if args.diagnose:
            for address in addresses:
                check_listener(address, args.port)
                print(f'{address}:{args.port} returned HTTP 403 (key required).')
            return
        path = args.chat_export
        if args.pick_export:
            choice = subprocess.run(
                ['/usr/bin/osascript', '-e', 'POSIX path of (choose file with prompt "Choose your ChatGPT export ZIP or conversations JSON")'],
                capture_output=True, text=True
            )
            if choice.returncode:
                parser.exit(1, 'File selection canceled or unavailable. You can also use --chat-export with a file path.\n')
            path = P(choice.stdout.rstrip('\n'))
        rows = []
        if path:
            path = path.expanduser()
            if not path.is_file():
                parser.error('Export file not found. Use --pick-export to choose the downloaded ZIP or JSON.')
            try:
                rows = chats(path)
            except (OSError, ValueError, zipfile.BadZipFile, AttributeError, TypeError, RuntimeError) as exc:
                parser.error(f'Cannot import chat export: {exc}')
            print(f'Imported {len(rows)} ChatGPT conversations.', flush=True)
        STATE.mkdir(mode=0o700, exist_ok=True)
        Q.mkdir(exist_ok=True)
        if DB.exists():
            db.update(json.loads(DB.read_text()))
            files.filed.update({r['dest']:r['dest_stamp'] for r in db.values() if r.get('action')=='organize' and r.get('dest_stamp')})
        if args.files_only:
            Handler.files_only = True
            Handler.page = HTML.replace('<!--other-tools-->', '').replace('<!--other-tools-note-->', '')
            print('Reviewing personal folders. Applications and Apple Photos are available for browsing.', flush=True)
        else:
            rows += codex()
        items.update((x['id'], x) for x in rows)
        serve(Handler, addresses, args.port, token, interface)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, OSError) and exc.errno == errno.EADDRINUSE:
            parser.exit(1, f'Port {args.port} is in use. Stop the earlier SwipeClean in its Terminal with Control-C before relaunching.\n')
        parser.exit(1, f'SwipeClean: {exc}\n')


if __name__ == '__main__':
    main()
