from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parents[2]
manifest=json.loads((Path(__file__).resolve().parent/'ADDON_MANIFEST.json').read_text('utf-8'))
errors=[]
for r in manifest['files']:
    p=root/r['path']
    if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=r['sha256']: errors.append(r['path'])
if errors: raise SystemExit('CHECK FAILED: '+str(errors))
print('PASS:',len(manifest['files']),'files verified')
