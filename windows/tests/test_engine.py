import hashlib, os, tempfile, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
TD = os.environ.get('BARQ_TESTDATA', '/home/claude/testdata')
from barq import net, util, http_dl
from barq.limiter import RateLimiter
from barq.model import Item, HTTP

BASE = os.environ.get('BARQ_TEST_BASE', 'http://127.0.0.1:18080')
OUT = os.path.join(tempfile.gettempdir(), 'barq-test'); os.makedirs(OUT, exist_ok=True)
CFG = net.NetConfig(proxy_mode=0)
fails = 0
def check(name, ok, detail=''):
    global fails
    print(('PASS ' if ok else 'FAIL ') + name + (f'  ({detail})' if detail else ''))
    if not ok: fails += 1
def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()
BIG = sha(os.path.join(TD, 'big.bin')); SMALL = sha(os.path.join(TD, 'small.bin'))

def run(it, part, limiter=None, stop_after=None, timeout=60):
    res = {'done': False, 'err': None, 'stopped': False, 'probe': None}
    ev = threading.Event()
    def done(): res['done'] = True; ev.set()
    def fail(e): res['err'] = e; ev.set()
    def stopped(): res['stopped'] = True; ev.set()
    def probe(p): res['probe'] = p
    d = http_dl.SegmentedDownloader(it, lambda: part, CFG, 3, limiter or RateLimiter(0), RateLimiter(0), None, probe, done, fail, stopped)
    d.start()
    if stop_after: time.sleep(stop_after); d.stop()
    ev.wait(timeout)
    return res

it = Item(1, HTTP, f'{BASE}/files/big.bin'); it.connections = 8
p = f'{OUT}/big1.part'; t0 = time.time(); r = run(it, p); ms = (time.time() - t0) * 1000
check('segmented 8 conns', r['done'], f"err={r['err']} ms={ms:.0f} segs={len(it.segments)}")
check('segmented sha', r['done'] and sha(p) == BIG)
check('resumable detected', it.resumable is True and it.size == 20000000)
check('8 conns faster than 1 (<4.5s)', ms < 4500, f'{ms:.0f}ms')

it = Item(2, HTTP, f'{BASE}/files/big.bin'); it.connections = 2
p = f'{OUT}/big2.part'; r1 = run(it, p, stop_after=1.2)
check('stop works', r1['stopped'] and not r1['done'], f'dl={it.downloaded}')
it.connections = 6; r2 = run(it, p)
check('resume finished', r2['done'], str(r2['err']))
check('resume sha', r2['done'] and sha(p) == BIG)
check('dynamic split', len(it.segments) > 2, f'segs={len(it.segments)}')
check('counter == size', it.downloaded == 20000000, str(it.downloaded))

it = Item(3, HTTP, f'{BASE}/norange/small.bin'); p = f'{OUT}/s3.part'; r = run(it, p)
check('no-range', r['done'] and it.resumable is False and len(it.segments) == 1 and sha(p) == SMALL, str(r['err']))
it = Item(4, HTTP, f'{BASE}/chunked/small.bin'); p = f'{OUT}/s4.part'; r = run(it, p)
check('chunked unknown size', r['done'] and it.size == 3000000 and sha(p) == SMALL, f"{r['err']} size={it.size}")
it = Item(5, HTTP, f'{BASE}/files/small.bin'); it.connections = 4; p = f'{OUT}/s5.part'; t0 = time.time()
r = run(it, p, limiter=RateLimiter(1024 * 1024)); ms = (time.time() - t0) * 1000
check('limiter 1MB/s', r['done'] and sha(p) == SMALL and 2000 <= ms <= 4500, f'{ms:.0f}ms')
it = Item(6, HTTP, f'{BASE}/redirect'); p = f'{OUT}/s6.part'; r = run(it, p)
check('redirect', r['done'] and sha(p) == SMALL, f"{r['err']} {r['probe'] and r['probe'].final_url}")
pr = net.probe(net.Req(f'{BASE}/named'), CFG)
check('disposition utf8', pr.file_name == 'ملف تجربة.bin', repr(pr.file_name))
check('last-modified', pr.last_modified > 1400000000, str(pr.last_modified))
it = Item(8, HTTP, f'{BASE}/files/missing.bin'); r = run(it, f'{OUT}/x.part')
check('404', isinstance(r['err'], net.HttpError) and r['err'].code == 404, repr(r['err']))
check('batch', util.expand_pattern('https://s.com/img*.jpg', '1', '10', 3) [9] == 'https://s.com/img010.jpg')
check('letters', util.expand_pattern('p*.png', 'a', 'c', 0, True) == ['pa.png', 'pb.png', 'pc.png'])
check('name from url', util.name_from_url('https://x.com/a/My%20File.zip?x=1') == 'My File.zip')
check('gdrive', util.gdrive_direct('https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view') == 'https://drive.usercontent.google.com/download?id=1AbCdEfGhIjKlMnOp&export=download&confirm=t')
x = Item(9, HTTP, 'https://a.com/f.zip'); x.referer = 'https://a.com/'; x.file_name = 'f.zip'
e = util.ef2_parse(util.ef2_export([x]))
check('ef2', len(e) == 1 and e[0]['url'] == 'https://a.com/f.zip' and e[0]['referer'] == 'https://a.com/' and e[0]['file_name'] == 'f.zip')
check('magnet', util.magnet_hash('magnet:?xt=urn:btih:C12FE1C06BBA254A9DC9F519B335AA7C1367A88A&dn=x') == 'c12fe1c06bba254a9dc9f519b335aa7c1367a88a')
check('category', util.detect_category(util.default_categories(), 'movie.mkv', 'https://x.com/movie.mkv') == 'video')
check('hms', util.parse_hms('01:02:03') == 3723.0 and util.fmt_hms(3723) == '01:02:03')
it = Item(20, HTTP, f'{BASE}/files/big.bin'); it.connections = 1
p = f'{OUT}/dyn.part'; res = {}
ev = threading.Event()
d = http_dl.SegmentedDownloader(it, lambda: p, CFG, 3, RateLimiter(0), RateLimiter(0), None, lambda i: None, lambda: (res.update(ok=1), ev.set()), lambda e: (res.update(err=e), ev.set()), lambda: ev.set())
d.start(); time.sleep(0.6); d.set_connections(6); time.sleep(0.4); n_up = d._active; d.set_connections(2); time.sleep(0.5)
ev.wait(60)
check('connections change at once', res.get('ok') and sha(p) == BIG and n_up >= 5, f"up={n_up} segs={len(it.segments)} err={res.get('err')}")
# a connection asks for its part piece by piece when the site slows long requests down (YouTube)
it = Item(21, HTTP, f'{BASE}/count/big.bin'); it.connections = 4; it.chunk_size = 1024 * 1024
p = f'{OUT}/chunks.part'; r = run(it, p)
import urllib.request
asked = int(urllib.request.urlopen(f'{BASE}/ranges').read())
check('pieces of 1 MB', r['done'] and sha(p) == BIG and asked >= 20, f"requests={asked} err={r['err']}")
# headers a site asks for go with every request; the program keeps its own Accept-Encoding
import json as _json
rq = net.open_url(net.Req(f'{BASE}/echo', headers={'X-Barq-Test': 'yes', 'Accept-Encoding': 'gzip', 'Sec-Fetch-Mode': 'navigate'}), CFG)
got = _json.loads(rq.read(65536)); rq.close()
check('extra headers', got.get('X-Barq-Test') == 'yes' and got.get('Sec-Fetch-Mode') == 'navigate' and got.get('Accept-Encoding') == 'identity', str(got))
# speed and time left
from barq.limiter import SpeedMeter
m = SpeedMeter()
for t in range(0, 11):
    sp = m.add(float(t), t * 1000000)
check('speed meter', 990000 < sp < 1010000 and 89 <= m.eta(90000000) <= 91, f'speed={sp:.0f} eta={m.eta(90000000)}')
sp = m.add(11.0, 10000000)  # a moment without data
check('time left stays', m.eta(90000000) > 0, f'eta={m.eta(90000000)}')
print('ALL PASSED' if fails == 0 else f'{fails} FAILED')
sys.exit(1 if fails else 0)
