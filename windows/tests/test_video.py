import os, shutil, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
os.environ['BARQ_DATA'] = '/tmp/barqv/data'; shutil.rmtree('/tmp/barqv', ignore_errors=True)
from barq import config, manager, model, video
B = 'http://127.0.0.1:18080'
fails = 0
def check(n, ok, d=''):
    global fails; print(('PASS ' if ok else 'FAIL ') + n + (f'  ({d})' if d else '')); fails += 0 if ok else 1
s = config.Settings(); s.main_dir = '/tmp/barqv/dl'
m = manager.Manager(s)
def wait(c, t=90):
    e = time.time() + t
    while time.time() < e:
        if c(): return True
        time.sleep(0.2)
    return False
info = video.get_info(s, f'{B}/files/clip.mp4')
check('info', info.get('duration') or info.get('formats') or info.get('url'), list(info.keys())[:8])
for q, name in (('best', 'v1.mp4'), ('mp3', 'v2.mp3'), ('360', 'v3.mp4')):
    it = m.new_item(f'{B}/files/clip.mp4', kind=model.VIDEO, file_name=name, v_quality=q)
    m.add(it, start=True)
    ok = wait(lambda: it.status in (model.DONE, model.ERROR))
    check(f'video {q}', it.status == model.DONE and os.path.exists(os.path.join(it.dir, it.file_name)), f'{it.status} {it.error} {it.file_name}')
it = m.new_item(f'{B}/hls/index.m3u8', kind=model.VIDEO, file_name='stream.mp4', v_quality='best')
m.add(it, start=True); wait(lambda: it.status in (model.DONE, model.ERROR))
check('hls', it.status == model.DONE, f'{it.error} {it.file_name}')
it = m.new_item(f'{B}/files/clip.mp4', kind=model.VIDEO, file_name='part.mp4', v_quality='best', v_start=2.0, v_end=5.0, v_exact=False)
m.add(it, start=True); wait(lambda: it.status in (model.DONE, model.ERROR))
import subprocess, json
d = None
if it.status == model.DONE:
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', os.path.join(it.dir, it.file_name)], capture_output=True, text=True)
    d = float(json.loads(r.stdout)['format']['duration'])
check('section cut ~3s', it.status == model.DONE and d and 2.0 < d < 5.0, f'{it.error} {d}')
m.shutdown()
print('ALL PASSED' if not fails else f'{fails} FAILED'); sys.exit(1 if fails else 0)
