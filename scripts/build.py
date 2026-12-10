#!/usr/bin/env python3
"""Build unchanged upstream AppImages as pacman packages; never execute upstream binaries."""
import base64, hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote
import yaml
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'dist'

def fetch(url):
    return urlopen(Request(url, headers={'User-Agent':'personal-arch-repo'}), timeout=90)

def xlibrary_metadata():
    """Use the official stable Linux updater manifest, not website scraping."""
    with fetch('https://dl.xlibrary.app/latest-linux.yml') as f:
        data=yaml.safe_load(f)
    version=str(data['version'])
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)+',version):
        raise RuntimeError('Unexpected XLibrary version')
    filename=f'XLibrary-{version}-x86_64.AppImage'
    url='https://dl.xlibrary.app/'+filename
    entries=[i for i in data.get('files',[]) if i.get('url')==url]
    if len(entries)!=1 or data.get('path')!=url:
        raise RuntimeError('Missing or ambiguous XLibrary x86_64 AppImage')
    entry=entries[0]
    sha=base64.b64decode(entry['sha512'],validate=True)
    if len(sha)!=64 or (data.get('sha512') and data['sha512']!=entry['sha512']):
        raise RuntimeError('Invalid or inconsistent XLibrary SHA512')
    return {'version':version,'name':filename,'url':url,'digest':'sha512:'+sha.hex()}

def metadata():
    with fetch('https://api.github.com/repos/nessli420/aurora/releases/latest') as f: a=json.load(f)
    candidates=[x for x in a['assets'] if re.search(r'\.appimage(?:\.(?:zip|tar\.gz|tgz|tar\.xz|tar\.zst|tar\.bz2|tar|gz|xz|bz2|zst))?$', x['name'],re.I) or ('appimage' in x['name'].lower() and x['name'].lower().endswith('.zip'))]
    candidates=[x for x in candidates if not re.search(r'arm|aarch|i[36]86',x['name'],re.I)]
    if not candidates: raise RuntimeError('No Aurora x86_64 AppImage asset')
    candidates.sort(key=lambda x: (not bool(re.search(r'x86_64|amd64|x64',x['name'],re.I)),not x['name'].lower().endswith('.appimage')))
    x=candidates[0]
    assert x['browser_download_url'].startswith('https://github.com/nessli420/aurora/releases/download/')
    with fetch('https://api.hayase.watch/files/latest-linux.yml') as f: h=yaml.safe_load(f)
    path=h['path']; assert re.fullmatch(r'[A-Za-z0-9._+ -]+\.AppImage',path,re.I), 'Unexpected Hayase path'
    sha=h.get('sha512') or next((i.get('sha512') for i in h.get('files',[]) if i.get('url')==path),None)
    if not sha: raise RuntimeError('Hayase manifest missing SHA512')
    result={'aurora':{'version':a['tag_name'].lstrip('vV'),'name':x['name'],'url':x['browser_download_url'],'digest':x.get('digest') or ''},'hayase':{'version':str(h['version']),'name':path,'url':'https://api.hayase.watch/files/'+quote(path),'digest':'sha512:'+base64.b64decode(sha,validate=True).hex()}}
    if os.environ.get('ENABLE_XLIBRARY_PUBLISH')=='true':
        icon=ROOT/'packages'/'xlibrary-appimage'/'xlibrary.png'
        if not icon.is_file():
            raise RuntimeError('Upload the original XLibrary PNG icon before enabling the package')
        result['xlibrary']=xlibrary_metadata()
    return result

def digest(path,algo='sha256'):
    with path.open('rb') as f: return hashlib.file_digest(f,algo).hexdigest()

def extract(src,dst):
    n=src.name.lower()
    if n.endswith('.appimage'): shutil.copyfile(src,dst)
    elif n.endswith(('.appimage.gz','.appimage.xz','.appimage.bz2','.appimage.zst')):
        cmd=next(c for ext,c in [('.gz','gzip'),('.xz','xz'),('.bz2','bzip2'),('.zst','zstd')] if n.endswith(ext))
        with dst.open('wb') as f: subprocess.run([cmd,'-dc',str(src)],stdout=f,check=True)
    else:
        entries=subprocess.check_output(['bsdtar','-tf',str(src)],text=True).splitlines()
        entries=[x for x in entries if x.lower().endswith('.appimage') and not re.search(r'arm|aarch|i[36]86',x,re.I)]
        if len(entries)!=1: raise RuntimeError(f'Ambiguous archive contents: {entries}')
        with dst.open('wb') as f: subprocess.run(['bsdtar','-xOf',str(src),'--',entries[0]],stdout=f,check=True)
    with dst.open('rb') as f: header=f.read(20)
    if header[:6]!=b'\x7fELF\x02\x01' or header[8:11] not in (b'AI\x01',b'AI\x02') or header[18:20]!=b'\x3e\x00': raise RuntimeError('Not an x86_64 AppImage')

def main():
    OUT.mkdir(exist_ok=True)
    m=metadata()
    for name,info in m.items():
        p=ROOT/'packages'/f'{name}-appimage'
        version=info['version']; assert re.fullmatch(r'[0-9][A-Za-z0-9._+]*',version), f'Unsupported version {version}'
        info['recipe']=hashlib.sha256(b''.join(x.read_bytes() for x in sorted(p.iterdir()) if x.is_file() and x.name!='PKGBUILD')).hexdigest()
    old=json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv)>1 and Path(sys.argv[1]).is_file() else {}
    for name,info in m.items():
        prev=old.get(name,{})
        same=all(prev.get(k)==v for k,v in info.items())
        info['pkgrel']=prev.get('pkgrel',1) if same else (prev.get('pkgrel',0)+1 if prev.get('version')==info['version'] else 1)
        if prev and subprocess.check_output(['vercmp',info['version'],prev['version']],text=True).strip()=='-1': raise RuntimeError('Upstream version went backwards')
    if m==old:
        print('No updates'); return
    # Rebuild all enabled packages with unique version-release filenames.
    for name,info in m.items():
        prev=old.get(name,{})
        if prev and info['version']==prev.get('version') and info['pkgrel']==prev.get('pkgrel'):
            info['pkgrel']+=1
    for name,info in m.items():
        p=ROOT/'packages'/f'{name}-appimage'
        with tempfile.TemporaryDirectory() as t:
            work=Path(t); shutil.copytree(p,work/'recipe'); recipe=work/'recipe'
            assert Path(info['name']).name==info['name']
            src=work/info['name']; dst=recipe/f'{name}.AppImage'
            with fetch(info['url']) as f, src.open('wb') as o: shutil.copyfileobj(f,o)
            if info['digest']:
                algo,expected=info['digest'].split(':',1)
                if digest(src,algo)!=expected.lower(): raise RuntimeError('Upstream checksum mismatch')
            else: raise RuntimeError('Upstream asset has no digest; refusing automatic publication')
            extract(src,dst)
            icon='aurora.svg' if name=='aurora' else f'{name}.png'
            sums=' '.join("'"+digest(recipe/x)+"'" for x in [dst.name,f'{name}.desktop',icon])
            (recipe/'PKGBUILD').write_text((recipe/'PKGBUILD.in').read_text().replace('@VERSION@',info['version']).replace('@REL@',str(info['pkgrel'])).replace('@CHECKSUMS@',sums))
            subprocess.run(['makepkg','--force','--nodeps','--noconfirm'],cwd=recipe,env={**os.environ,'PKGDEST':str(OUT)},check=True)
            shutil.copyfile(recipe/'PKGBUILD',OUT/f'{name}.PKGBUILD.txt')
    (OUT/'manifest.json').write_text(json.dumps(m,indent=2)+'\n')
if __name__=='__main__': main()
