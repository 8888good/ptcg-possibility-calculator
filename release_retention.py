"""Prune owned release artifacts, preserving latest/checkpoints and game records.

Default is a read-only plan. --apply first makes integrity-checked SQLite
backups, then sends obsolete immediate children to Windows' Recycle Bin.
No permanent-delete fallback, no traversal or deletion outside --root.
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import argparse,ctypes,hashlib,json,os,re,sqlite3,subprocess,sys,tempfile,zipfile
from contextlib import closing

RULES = json.loads((Path(__file__).parent/'config/release-retention.json').read_text(encoding='utf-8'))
VERSION = r'\d+\.\d+(?:\.\d+)?'
RELEASE = re.compile(r'^(?:PTCG-Windows|PTCG-Source|舊版備份)-(?P<version>'+VERSION+r')(?:-\d+)?(?:（原[^）]+）)?(?:\.zip)?$')
ASSET = re.compile(r'^PTCG-[A-Za-z0-9_.-]+-(?P<version>'+VERSION+r')\.(?:json|png|jpg|pdf|txt)$')
SHORTCUT = re.compile(r'^開啟上一版(?P<version>'+VERSION+r')\.lnk$')
PROTECTED_NAMES = {'PTCG-Strategy-Assistant','PTCG-Source.zip','PTCG-Windows.zip','開啟對戰桌面.lnk'}


def display_version(version):
    parts = str(version).split('.')
    if len(parts)==3 and parts[-1]=='0': parts.pop()
    version = '.'.join(parts)
    return RULES['aliases'].get(version,version)


def retain(version,latest):
    version = display_version(version)
    return version==display_version(latest) or version[-1] in RULES['keep_last_digits']


def checked_child(root,path):
    root = Path(root).resolve()
    path = Path(path)
    absolute = Path(os.path.abspath(path))
    if absolute.parent!=root or absolute==root or not path.resolve().is_relative_to(root):
        raise ValueError('Refusing a target outside the selected root: '+str(path))
    if path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):
        raise ValueError('Refusing a symlink/junction target: '+str(path))
    return absolute


def artifact_version(path):
    match = RELEASE.fullmatch(path.name) or ASSET.fullmatch(path.name) or SHORTCUT.fullmatch(path.name)
    if match: return match['version']
    if path.is_dir() and path.name=='PTCG-Windows':
        guide = path/'PTCG-Assistant/使用說明.txt'
        if guide.is_file():
            first = guide.read_text(encoding='utf-8-sig').splitlines()[0]
            match = re.search(r'('+VERSION+r')\s*$',first)
            if match: return match[1]
    return None


def running_apps():
    if os.name!='nt': return []
    # Constant read-only shell code; no path is interpolated into a command.
    code = '''[Console]::OutputEncoding = [Text.UTF8Encoding]::new();
$items = @(Get-Process -Name PTCG-Assistant -ErrorAction SilentlyContinue | ForEach-Object { [PSCustomObject]@{path=$_.Path; id=$_.Id} });
ConvertTo-Json -InputObject $items -Compress'''
    run = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',code],
                         capture_output=True,encoding='utf-8-sig',check=True,timeout=20)
    items = json.loads(run.stdout or '[]')
    if any(not item.get('path') for item in items):
        raise RuntimeError('A running PTCG process could not be identified; cleanup stopped.')
    return [Path(item['path']).resolve() for item in items]


def inventory(root,latest,extra_names=(),running=()):
    root = Path(root).resolve()
    result = {'root':str(root),'latest':display_version(latest),'keep':[],'remove':[],'skipped':[]}
    for path in sorted(root.iterdir(),key=lambda p:p.name):
        if path.name in PROTECTED_NAMES or path.name.startswith('牌局資料保留-'): continue
        version = artifact_version(path)
        explicitly_old = path.name in extra_names
        if version is None and not explicitly_old: continue
        if version and retain(version,latest):
            result['keep'].append({'name':path.name,'version':display_version(version)})
            continue
        checked_child(root,path)
        if path.is_dir() and any(p.is_relative_to(path.resolve()) for p in running):
            result['skipped'].append({'name':path.name,'reason':'程式仍在執行，保留未刪。'})
            continue
        result['remove'].append({'name':path.name,'version':display_version(version) if version else '過期預覽／捷徑'})
    return result


def backup_games(root,candidates,date):
    root = Path(root).resolve()
    records=[]
    with tempfile.TemporaryDirectory(prefix='ptcg-retention-') as directory:
        stage = Path(directory)
        for item in candidates:
            folder = checked_child(root,root/item['name'])
            if not folder.is_dir(): continue
            for source in folder.rglob('*.db'):
                if '_internal' in source.relative_to(folder).parts: continue
                if not source.resolve().is_relative_to(root): raise ValueError('Unsafe database link: '+str(source))
                target = stage/f'database-{len(records)}.db'
                with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as src:
                    with closing(sqlite3.connect(target)) as dst:
                        src.backup(dst)
                        if dst.execute('pragma integrity_check').fetchone()[0]!='ok':
                            raise RuntimeError('Database integrity check failed: '+str(source))
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
                records.append({'source':str(source.relative_to(root)),'archive_path':'sqlite/'+digest+'.db','stage':target})
            for source in folder.rglob('*'):
                if not source.is_file() or source.suffix.lower() not in {'.json','.csv'}: continue
                relative = source.relative_to(folder)
                if any(part in {'_internal','examples','official-card-cache'} for part in relative.parts): continue
                if not source.resolve().is_relative_to(root): raise ValueError('Unsafe export link: '+str(source))
                records.append({'source':str(source.relative_to(root)),'archive_path':'exports/'+source.relative_to(root).as_posix(),'stage':source})
        if not records: return None,0
        target = root/f'牌局資料保留-{date}.zip'
        index=2
        while target.exists():
            target=root/f'牌局資料保留-{date}-{index}.zip'
            index+=1
        with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
            written=set()
            for record in records:
                if record['archive_path'] not in written:
                    archive.write(record['stage'],record['archive_path'])
                    written.add(record['archive_path'])
            archive.writestr('來源對照.json',json.dumps([{k:v for k,v in r.items() if k!='stage'} for r in records],ensure_ascii=False,indent=2))
        with zipfile.ZipFile(target) as archive:
            if archive.testzip() is not None: raise RuntimeError('Data backup ZIP failed verification.')
        return str(target),len(records)


def recycle(root,path):
    path = checked_child(root,path)
    if os.name!='nt': raise RuntimeError('Apply is Windows-only; no permanent-delete fallback.')
    from ctypes import wintypes
    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_=[('hwnd',wintypes.HWND),('wFunc',wintypes.UINT),('pFrom',wintypes.LPCWSTR),
                  ('pTo',wintypes.LPCWSTR),('fFlags',ctypes.c_ushort),('fAnyOperationsAborted',wintypes.BOOL),
                  ('hNameMappings',ctypes.c_void_p),('lpszProgressTitle',wintypes.LPCWSTR)]
    buffer = ctypes.create_unicode_buffer(str(path)+'\0\0')
    operation = SHFILEOPSTRUCTW()
    operation.wFunc=3  # FO_DELETE; FOF_ALLOWUNDO sends to the Recycle Bin
    operation.pFrom=ctypes.cast(buffer,wintypes.LPCWSTR)
    operation.fFlags=0x40|0x10|0x4|0x400  # ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    if code or operation.fAnyOperationsAborted or path.exists():
        raise RuntimeError(f'Recycle Bin operation failed ({code}); kept/reported target: {path}')


def prune(root,latest,extra_names=(),apply=False,date=None):
    root = Path(root).resolve(strict=True)
    running = running_apps() if apply else []
    plan = inventory(root,latest,extra_names,running)
    if not apply: return plan
    date = date or datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%d')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date): raise ValueError('Invalid backup date.')
    backup,count=backup_games(root,plan['remove'],date)
    plan.update(data_backup=backup,saved_data_files=count,removed=[],failures=[])
    for item in plan['remove']:
        path=checked_child(root,root/item['name'])
        current=running_apps() if path.is_dir() else []
        if any(p.is_relative_to(path.resolve()) for p in current):
            plan['skipped'].append({'name':path.name,'reason':'程式在清理期間被開啟，保留未刪。'})
            continue
        try:
            recycle(root,path)
            plan['removed'].append(item['name'])
        except Exception as exc:
            plan['failures'].append({'name':item['name'],'error':str(exc)})
    return plan


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--latest',required=True)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--obsolete-name',action='append',default=[])
    parser.add_argument('--date')
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    if not re.fullmatch(VERSION,args.latest): parser.error('Invalid latest version.')
    result=prune(args.root,args.latest,args.obsolete_name,args.apply,args.date)
    body=json.dumps(result,ensure_ascii=False,indent=2)
    if args.report: args.report.write_text(body,encoding='utf-8')
    print(body)
    return 1 if result.get('failures') else 0


if __name__=='__main__': raise SystemExit(main())
