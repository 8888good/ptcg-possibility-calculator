"""Build and smoke-test the Windows distribution. Requires pyinstaller."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import ssl

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dist-dir', type=Path, default=ROOT.parent / 'PTCG-Windows')
    parser.add_argument('--verify-only', action='store_true')
    parser.add_argument('--check-network', metavar='DECK_CODE', help='以封裝後執行檔實際匯入指定官方牌組')
    args = parser.parse_args()
    if sys.platform != 'win32':
        raise SystemExit('本封裝腳本僅適用 Windows。')
    if not args.verify_only:
        extra_data = ['--add-data', str(ROOT / 'config') + os.pathsep + 'config']
        # The bundled Codex Python ssl module loads this runtime trust-policy
        # file next to ssl.py. Preserve it unchanged in the frozen runtime.
        # Stock Python does not require or ship this file.
        runtime_trust_file = Path(ssl.__file__).with_name('codex-rejected-cas.pem')
        if runtime_trust_file.is_file():
            extra_data += ['--add-data', str(runtime_trust_file) + os.pathsep + '.']
        subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onedir',
                        *extra_data,
                        '--distpath', str(args.dist_dir), '--workpath', str(ROOT / 'build'),
                        '--specpath', str(ROOT / 'build'), '--name', 'PTCG-Assistant', str(ROOT / 'main.py')], check=True)
    app_dir = args.dist_dir.resolve() / 'PTCG-Assistant'
    runtime_trust_file = Path(ssl.__file__).with_name('codex-rejected-cas.pem')
    if runtime_trust_file.is_file():
        import shutil
        shutil.copyfile(runtime_trust_file, app_dir / '_internal' / runtime_trust_file.name)
    # Qt uses Windows' unversioned ICU API. A different ICU DLL on a development
    # PATH (for example from Git) can be collected under the same name, but only
    # export suffixed ICU functions. Do not ship that incompatible collision.
    icu = app_dir / '_internal' / 'icuuc.dll'
    if icu.exists():
        import pefile
        pe = pefile.PE(str(icu))
        names = {s.name for s in pe.DIRECTORY_ENTRY_EXPORT.symbols}
        pe.close()
        if b'ucnv_open' not in names:
            icu.unlink()
            print('Excluded incompatible ICU DLL; using the Windows system ICU API.')
    env = os.environ.copy()
    env.pop('PYTHONPATH', None)
    env.pop('QT_QPA_PLATFORM', None)
    import tempfile
    with tempfile.TemporaryDirectory(prefix='ptcg-smoke-') as directory:
        subprocess.run([str(app_dir / 'PTCG-Assistant.exe'), '--self-check', '--data-dir', directory,
                        '--screenshot', str(Path(directory) / 'startup.png')], env=env, check=True, timeout=30)
        if not (Path(directory) / 'startup.png').is_file():
            raise RuntimeError('介面截圖未產生，啟動驗證失敗。')
        if args.check_network:
            output = Path(directory) / 'imported.json'
            subprocess.run([str(app_dir / 'PTCG-Assistant.exe'), '--import-deck', args.check_network,
                            '--data-dir', directory, '--output', str(output)], env=env, check=True, timeout=180)
            import json
            from src.models import GameState
            imported = GameState.from_dict(json.loads(output.read_text(encoding='utf-8')))
            imported.validate()
            print(f'Packaged network import verified: {sum(imported.deck.counts.values())} cards.')
    print('Windows desktop startup verified.')


if __name__ == '__main__':
    main()
