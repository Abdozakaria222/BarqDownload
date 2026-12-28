"""Test server: ranges, no-range, chunked, redirect, named file; each connection is throttled."""
import http.server, os, re, sys, time, urllib.parse
ROOT = sys.argv[1]; PORT = int(sys.argv[2]); BPS = 4 * 1024 * 1024
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *a): pass
    def body(self, f, length):
        sent = 0; t0 = time.time()
        while sent < length:
            c = f.read(min(65536, length - sent))
            if not c: break
            try: self.wfile.write(c)
            except Exception: return
            sent += len(c); d = sent / BPS - (time.time() - t0)
            if d > 0: time.sleep(d)
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); path = u.path; disp = None
        if path == '/redirect':
            self.send_response(302); self.send_header('Location', '/files/small.bin'); self.send_header('Set-Cookie', 'sid=abc; Path=/'); self.send_header('Content-Length', '0'); self.end_headers(); return
        if path == '/named':
            path = '/files/small.bin'; disp = "attachment; filename*=UTF-8''%D9%85%D9%84%D9%81%20%D8%AA%D8%AC%D8%B1%D8%A8%D8%A9.bin"
        if path == '/page.html':
            html = b'<html><body><a href="files/small.bin">Small <b>file</b></a> <img src="/files/pic.jpg"> <a href="sub/next.html">next</a> https://cdn.example.com/v.mp4</body></html>'
            self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(html))); self.end_headers(); self.wfile.write(html); return
        if path == '/echo':
            import json
            body = json.dumps({k: v for k, v in self.headers.items()}).encode()
            self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
        if path.startswith('/count/'):
            H.ranges = getattr(H, 'ranges', 0) + 1
            path = '/files/' + path.split('/')[-1]
        if path == '/ranges':
            body = str(getattr(H, 'ranges', 0)).encode()
            self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body); return
        if path == '/sub/next.html':
            html = b'<html><a href="../files/big.bin">big</a><a href="doc.pdf">doc</a></html>'
            self.send_response(200); self.send_header('Content-Type', 'text/html'); self.send_header('Content-Length', str(len(html))); self.end_headers(); self.wfile.write(html); return
        norange = path.startswith('/norange/'); chunked = path.startswith('/chunked/')
        fp = os.path.join(ROOT, path.split('/')[-1])
        if not os.path.isfile(fp):
            self.send_response(404); self.send_header('Content-Length', '0'); self.end_headers(); return
        size = os.path.getsize(fp); rng = self.headers.get('Range')
        with open(fp, 'rb') as f:
            if chunked:
                self.send_response(200); self.send_header('Transfer-Encoding', 'chunked'); self.end_headers()
                while True:
                    c = f.read(65536)
                    if not c: break
                    try: self.wfile.write(b'%x\r\n' % len(c) + c + b'\r\n')
                    except Exception: return
                self.wfile.write(b'0\r\n\r\n'); return
            m = re.match(r'bytes=(\d+)-(\d*)', rng or '')
            if m and not norange:
                s = int(m.group(1)); e = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
                if s >= size:
                    self.send_response(416); self.send_header('Content-Length', '0'); self.end_headers(); return
                self.send_response(206); self.send_header('Content-Range', f'bytes {s}-{e}/{size}'); self.send_header('Content-Length', str(e - s + 1))
                if disp: self.send_header('Content-Disposition', disp)
                self.send_header('Last-Modified', 'Wed, 21 Oct 2015 07:28:00 GMT')
                self.end_headers(); f.seek(s); self.body(f, e - s + 1)
            else:
                self.send_response(200); self.send_header('Content-Length', str(size))
                if disp: self.send_header('Content-Disposition', disp)
                self.end_headers(); self.body(f, size)
class S(http.server.ThreadingHTTPServer): daemon_threads = True
S(('127.0.0.1', PORT), H).serve_forever()
