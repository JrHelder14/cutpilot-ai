"""Amostra de memória do sistema no Windows, incluindo processos externos."""
import ctypes
import sys
import threading


def memory_snapshot():
    if sys.platform != 'win32': return None
    class MemoryStatus(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong),('total',ctypes.c_ulonglong),
                  ('available',ctypes.c_ulonglong),('page_total',ctypes.c_ulonglong),('page_available',ctypes.c_ulonglong),
                  ('virtual_total',ctypes.c_ulonglong),('virtual_available',ctypes.c_ulonglong),('extended',ctypes.c_ulonglong)]
    status=MemoryStatus(); status.length=ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)): return None
    return {'total_bytes':status.total,'available_bytes':status.available,'used_percent':status.load}


class PeakSampler:
    """Pico amostrado de RAM física do sistema, não de um processo."""
    def __init__(self, interval=.5):
        self.stop_event=threading.Event(); self.interval=interval; self.peak=0
        self.thread=threading.Thread(target=self._run,daemon=True)
    def start(self): self.thread.start()
    def _run(self):
        while not self.stop_event.is_set():
            sample=memory_snapshot()
            if sample: self.peak=max(self.peak,sample['total_bytes']-sample['available_bytes'])
            self.stop_event.wait(self.interval)
    def stop(self):
        self.stop_event.set(); self.thread.join(timeout=2)
        return self.peak or None
