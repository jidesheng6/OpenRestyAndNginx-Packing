"""Fetch locked public sources; never accepts a download without its SHA256."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEST = ROOT / '.cache/sw64-toolchain'

def fetch(item):
    name = item['name']
    if Path(name).name != name or len(item['sha256']) != 64:
        raise ValueError('Invalid source lock entry')
    target = DEST / name
    expected = item['sha256']
    def valid(path):
        return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected
    if valid(target):
        return name + ' (verified cache)'
    if name.endswith('.patch'):
        data = (HERE/'patches'/name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError('Bundled patch mismatch: ' + name)
        target.write_bytes(data)
    else:
        temp = target.with_suffix(target.suffix+'.part')
        for attempt in range(4):
            try:
                request = urllib.request.Request(item['url'], headers={'User-Agent':'sw64-toolchain-actions'})
                with urllib.request.urlopen(request,timeout=120) as response, temp.open('wb') as output:
                    while True:
                        block=response.read(1024*1024)
                        if not block: break
                        output.write(block)
                if not valid(temp): raise ValueError('SHA256 mismatch: '+name)
                os.replace(temp,target)
                break
            except Exception:
                if temp.exists(): temp.unlink()
                if attempt == 3: raise
                time.sleep(3*(attempt+1))
    if not valid(target): raise ValueError('Source mismatch: '+name)
    return name+' (verified)'

def main():
    DEST.mkdir(parents=True,exist_ok=True)
    entries=json.loads((HERE/'sources.lock.json').read_text(encoding='utf8'))
    profile=os.environ.get('TARGET_PROFILE','uos-glibc234')
    if profile=='kylin-glibc228':
        entries=[e for e in entries if not e['name'].endswith('.rpm')]
        entries+=json.loads((HERE/'kylin-sources.lock.json').read_text(encoding='utf8'))
    elif profile!='uos-glibc234':raise ValueError('Unknown target profile')
    entries+=json.loads((HERE/'tools.lock.json').read_text(encoding='utf8'))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(fetch,entries): print(result,flush=True)
    (DEST/'SHA256SUMS').write_bytes(''.join(r['sha256']+'  '+r['name']+'\n' for r in entries).encode('utf8'))
    (DEST/'ACTIVE-SOURCE-MANIFEST.json').write_text(json.dumps(entries,indent=2),encoding='utf8')

if __name__ == '__main__': main()
