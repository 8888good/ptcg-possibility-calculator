"""Verify frozen application bytecode against source (requires PyInstaller)."""
import argparse,marshal
from pathlib import Path
from types import CodeType
from PyInstaller.archive.readers import CArchiveReader
ROOT=Path(__file__).resolve().parents[1]

def identity(code):
    return (code.co_code,tuple(identity(v) if isinstance(v,CodeType) else v for v in code.co_consts),
        code.co_names,code.co_varnames,code.co_freevars,code.co_cellvars,code.co_flags,
        code.co_argcount,code.co_posonlyargcount,code.co_kwonlyargcount)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--exe',type=Path,required=True);args=parser.parse_args()
    reader=CArchiveReader(str(args.exe));pyz=reader.open_embedded_archive('PYZ.pyz');checked=0;not_bundled=[]
    for p in sorted((ROOT/'src').glob('*.py')):
        if p.stem=='__init__':continue
        name='src.'+p.stem
        if name not in pyz.toc:
            not_bundled.append(name);continue
        assert identity(pyz.extract(name))==identity(compile(p.read_text(encoding='utf-8-sig'),str(p),'exec')),name
        checked+=1
    assert identity(marshal.loads(reader.extract('main')))==identity(compile((ROOT/'main.py').read_text(encoding='utf-8-sig'),'main.py','exec'))
    assert 'src.ui' in pyz.toc and 'src.battlefield_ui' in pyz.toc
    print(f'Verified {checked} bundled source modules and main; non-entry modules not bundled: {not_bundled}')
if __name__=='__main__':main()
