"""Local playback server. It only serves one verified media file per session."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import mimetypes, re, secrets, threading

class MediaServer:
    def __init__(self):
        owner=self
        self.document=None
        self.asset=None
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_HEAD(self): self.serve(False)
            def do_GET(self): self.serve(True)
            def serve(self,body):
                if self.headers.get('Host')!=owner.host:return self.send_error(404)
                if owner.document and self.path==owner.document[0]:
                    page=owner.document[1]
                    self.send_response(200)
                    self.send_header('Content-Type','text/html; charset=utf-8')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('X-Frame-Options','DENY')
                    self.send_header('Referrer-Policy','no-referrer')
                    self.send_header('Content-Length',str(len(page)))
                    self.end_headers()
                    if body:self.wfile.write(page)
                    return

                now=owner.asset
                if not now or self.path!=now[0] or self.headers.get("Host")!=owner.host:
                    return self.send_error(404)
                target=now[1]
                try:
                    length=target.stat().st_size
                    first, last=0,length-1
                    span=self.headers.get('Range','')
                    if span:
                        m=re.fullmatch(r'bytes=(\d*)-(\d*)',span.strip())
                        if not m or not any(m.groups()):return self.send_error(416)
                        if m[1]:
                            first=int(m[1]);last=min(int(m[2]),last) if m[2] else last
                        else:first=max(0,length-int(m[2]))
                        if first>last:return self.send_error(416)
                    with target.open('rb') as f:
                        f.seek(first)
                        self.send_response(206 if span else 200)
                        t=mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
                        self.send_header('Content-Type',t)
                        self.send_header('Cache-Control','private, no-store')
                        self.send_header('X-Content-Type-Options','nosniff')
                        self.send_header('Accept-Ranges','bytes')
                        if span:self.send_header('Content-Range',f'bytes {first}-{last}/{length}')
                        remaining=last-first+1
                        self.send_header('Content-Length',str(remaining))
                        self.end_headers()
                        while body and remaining and owner.asset is now:
                            chunk=f.read(min(remaining,256*1024))
                            if not chunk:break
                            self.wfile.write(chunk);remaining-=len(chunk)
                except (OSError,ValueError):return
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.host='127.0.0.1:'+str(self.server.server_port)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def home(self,html):
        self.document=('/app-'+secrets.token_urlsafe(32),html.encode('utf8'))
        return 'http://'+self.host+self.document[0]
    def offer(self,p):
        self.asset=('/'+secrets.token_urlsafe(32),Path(p))
        return 'http://'+self.host+self.asset[0]
    def close(self):
        self.asset=None
        self.server.shutdown()
        self.server.server_close()
