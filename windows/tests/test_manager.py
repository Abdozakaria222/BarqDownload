import hashlib, os, tempfile, shutil, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
TD = os.environ.get('BARQ_TESTDATA', '/home/claude/testdata')
ROOTD = os.path.join(tempfile.gettempdir(), 'barqdata')
os.environ['BARQ_DATA'] = os.path.join(ROOTD, 'data')
shutil.rmtree(ROOTD, ignore_errors=True)
from barq import config, manager, model
from barq.i18n import tx
BASE = os.environ.get('BARQ_TEST_BASE', 'http://127.0.0.1:18080')
fails = 0
def check(n, ok, d=''):
    global fails
    print(('PASS ' if ok else 'FAIL ') + n + (f'  ({d})' if d else ''))
    fails += 0 if ok else 1
def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()
BIG = sha(os.path.join(TD, 'big.bin')); SMALL = sha(os.path.join(TD, 'small.bin'))
class B(manager.Bus):
    def __init__(self): self.ev = []
    def emit(self, e, *a): self.ev.append((e, a))
s = config.Settings(); s.main_dir = os.path.join(ROOTD, 'dl'); s.play_sounds = False
bus = B(); m = manager.Manager(s, bus)
def wait(cond, t=30):
    end = time.time() + t
    while time.time() < end:
        if cond(): return True
        time.sleep(0.1)
    return False
it = m.new_item(f'{BASE}/files/big.bin')
check('category from name', it.category == '' and it.dir == os.path.join(ROOTD, 'dl'), f'{it.category} {it.dir}')
m.add(it, start=True)
check('done', wait(lambda: it.status == model.DONE), f'{it.status} {it.error}')
p = os.path.join(it.dir, it.file_name)
check('file sha', os.path.exists(p) and sha(p) == BIG, p)
check('no part left', not os.path.exists(p + '.part'))
it2 = m.new_item(f'{BASE}/named'); m.add(it2, start=True)
check('named done', wait(lambda: it2.status == model.DONE), f'{it2.status} {it2.error}')
check('content-disposition name', it2.file_name == 'ملف تجربة.bin', it2.file_name)
it3 = m.new_item(f'{BASE}/files/big.bin'); m.add(it3, start=True)
check('duplicate name numbered', wait(lambda: it3.status == model.DONE) and it3.file_name == 'big (2).bin', it3.file_name)
# queue of 3, one at a time
q = m.new_queue('Night')
its = [m.new_item(f'{BASE}/files/small.bin', file_name=f'q{i}.bin') for i in range(3)]
for x in its: x.queue_id = q.id; m.add(x, later=True)
check('queued status', all(x.status == model.QUEUED for x in its))
n0 = len(bus.ev)
m.start_queue(q.id)
wait(lambda: all(x.status == model.DONE for x in its))
seq = [(e, a[0].id) for e, a in bus.ev[n0:] if e in ('started', 'finished') and a and getattr(a[0], 'queue_id', None) == q.id]
mx = cur = 0
for e, i in seq:
    cur += 1 if e == 'started' else -1; mx = max(mx, cur)
check('one at a time', mx == 1 and len(seq) == 6, seq)
check('queue finished', wait(lambda: all(x.status == model.DONE for x in its)) and wait(lambda: not q.running, 5))
check('queue_done event', wait(lambda: any(e == 'queue_done' for e, a in bus.ev), 10))
# stop and resume
it4 = m.new_item(f'{BASE}/files/big.bin', file_name='stopme.bin'); it4.connections = 2; m.add(it4, start=True)
time.sleep(1.0); m.stop(it4)
check('stopped -> paused', wait(lambda: it4.status == model.PAUSED and it4.id not in m.jobs), it4.status)
check('part kept', os.path.exists(it4.part_path), it4.part_path)
m.start(it4)
check('resumed done', wait(lambda: it4.status == model.DONE) and sha(os.path.join(it4.dir, it4.file_name)) == BIG)
# checksum wrong
it5 = m.new_item(f'{BASE}/files/small.bin', file_name='bad.bin', checksum='0'*64); m.add(it5, start=True)
check('checksum error', wait(lambda: it5.status == model.ERROR) and 'checksum' in tx(it5.error), tx(it5.error))
it6 = m.new_item(f'{BASE}/files/small.bin', file_name='good.bin', checksum=SMALL); m.add(it6, start=True)
check('checksum ok', wait(lambda: it6.status == model.DONE), it6.error)
# 404 message
it7 = m.new_item(f'{BASE}/files/nothere.bin'); m.add(it7, start=True)
check('404 friendly', wait(lambda: it7.status == model.ERROR) and '404' in tx(it7.error), tx(it7.error))
# web page instead of file
it8 = m.new_item(f'{BASE}/page.html', file_name='thing.zip'); m.add(it8, start=True)
check('html page error', wait(lambda: it8.status == model.ERROR) and 'web page' in tx(it8.error), tx(it8.error))
# move / rename
err = m.move_rename(it6, os.path.join(ROOTD, 'dl', 'moved'), 'renamed.bin')
check('move done file', err is None and os.path.exists(os.path.join(ROOTD, 'dl', 'moved', 'renamed.bin')), err)
# max active
s.max_active = 1
a = m.new_item(f'{BASE}/files/small.bin', file_name='a1.bin'); b = m.new_item(f'{BASE}/files/small.bin', file_name='b1.bin')
m.add(a, start=True); m.add(b, start=True)
check('second waits', b.status == model.QUEUED, b.status)
check('both finish', wait(lambda: a.status == model.DONE and b.status == model.DONE), (a.status, b.status))
s.max_active = 0
# remove with files
m.remove([it3], delete_files=True)
check('removed + file deleted', it3.id not in m.items and not os.path.exists(os.path.join(it3.dir, 'big (2).bin')))
# limiter
s.limiter_on = True; s.limiter_kbs = 1024; m.apply_limits()
c = m.new_item(f'{BASE}/files/small.bin', file_name='lim.bin'); t0 = time.time(); m.add(c, start=True)
wait(lambda: c.status == model.DONE); dt = time.time() - t0
check('global limiter ~1MB/s', 2.0 < dt < 4.5, f'{dt:.1f}s')
s.limiter_on = False; m.apply_limits()
# save/load
m.save(); m2items = config.load_json('downloads.json', {})['items']
check('saved list', len(m2items) == len(m.items), f'{len(m2items)} vs {len(m.items)}')
# scheduler next start
q.start_enabled = True; q.start_time = '02:00'; q.daily = True; q.days = 0x7F
ns = m.next_start(q); check('next start', ns and 0 < ns - time.time() <= 86400, ns)
m.shutdown()
print('ALL PASSED' if not fails else f'{fails} FAILED'); sys.exit(1 if fails else 0)
