"""Offline JSON-lines bridge to the pinned two-player rules engine.

This engine is deliberately separate from the legacy probability model. Loading a
card definition here does not certify that the older strategy search supports it.
"""
from __future__ import annotations
import json, os, queue, shutil, subprocess, sys, threading
from pathlib import Path


def engine_root():
    base=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))
    return base/'full_engine'


def node_executable(root=None):
    root=Path(root or engine_root())
    candidates=[os.environ.get('PTCG_NODE',''),str(root/'runtime'/'node.exe'),
                str(Path(sys.executable).resolve().parents[1]/'node'/'bin'/'node.exe'),
                shutil.which('node') or '']
    for candidate in candidates:
        if candidate and Path(candidate).is_file(): return str(Path(candidate).resolve())
    raise RuntimeError('找不到完整對戰執行環境，請使用包含 Node.js 的完整安裝包。')


class NativeDuel:
    def __init__(self,root=None,timeout=45):
        self.root=Path(root or engine_root()).resolve();self.timeout=timeout
        worker=self.root/'dist'/'worker.cjs'
        if not worker.is_file(): raise RuntimeError('完整對戰引擎尚未建置。')
        flags=subprocess.CREATE_NO_WINDOW if sys.platform=='win32' else 0
        # PyInstaller's Windows DLL search directory is inherited by children.
        # Node must resolve its own/system DLLs rather than Qt/Python's copies.
        kernel=None;previous=None
        if sys.platform=='win32' and getattr(sys,'frozen',False):
            import ctypes
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.GetDllDirectoryW.argtypes=[ctypes.c_uint32,ctypes.c_wchar_p]
            kernel.SetDllDirectoryW.argtypes=[ctypes.c_wchar_p]
            buffer=ctypes.create_unicode_buffer(32768)
            if kernel.GetDllDirectoryW(len(buffer),buffer):previous=buffer.value
            if not kernel.SetDllDirectoryW(None):raise OSError('無法設定對戰執行環境的 DLL 搜尋路徑。')
        try:
            self.process=subprocess.Popen([node_executable(self.root),str(worker)],stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',bufsize=1,
                creationflags=flags,cwd=str(self.root))
        finally:
            if kernel is not None:kernel.SetDllDirectoryW(previous)
        self._responses=queue.Queue();self._lock=threading.Lock();self._id=0
        self._reader=threading.Thread(target=self._read,daemon=True);self._reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                try:self._responses.put(json.loads(line))
                except ValueError:self._responses.put({'ok':False,'error':'對戰引擎回傳格式錯誤。'})
        finally:self._responses.put({'ok':False,'error':'對戰引擎已停止。'})

    def request(self,op,**fields):
        with self._lock:
            if self.process.poll() is not None: raise RuntimeError('對戰引擎已停止。')
            self._id+=1
            self.process.stdin.write(json.dumps({'id':self._id,'op':op,**fields},ensure_ascii=False)+'\n')
            self.process.stdin.flush()
            try:response=self._responses.get(timeout=self.timeout)
            except queue.Empty:
                self.close();raise RuntimeError('對戰引擎回應逾時，已停止此工作程序。')
            if response.get('id')!=self._id or not response.get('ok'):
                raise ValueError(response.get('error','對戰引擎回應不同步。'))
            return response['result']

    def catalog(self):return self.request('catalog')
    def create(self,decks,seed=None,seat=0):
        fields={'decks':decks,'seat':seat}
        if seed is not None:fields['seed']=seed
        return self.request('create',**fields)
    def view(self,seat=0):return self.request('view',seat=seat)
    def act(self,kind,seat=0,**fields):return self.request('act',command={'kind':kind,'seat':seat,**fields},seat=seat)
    def export(self):return self.request('export')
    def load(self,data,seat=0):return self.request('load',data=data,seat=seat)
    def close(self):
        if getattr(self,'process',None):
            if self.process.poll() is None:
                try:self.process.stdin.close();self.process.wait(timeout=2)
                except (OSError,subprocess.TimeoutExpired):self.process.terminate();self.process.wait(timeout=5)
            if self.process.stdout:self.process.stdout.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
