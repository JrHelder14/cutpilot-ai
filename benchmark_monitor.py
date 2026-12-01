"""Mede monitor local em tempo real; CPU e memória referem-se ao sistema inteiro."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import time
import resource_metrics


def cpu_times():
    if sys.platform!='win32': return None
    class FileTime(ctypes.Structure):
        _fields_=[('low',ctypes.c_uint32),('high',ctypes.c_uint32)]
    idle=FileTime(); kernel=FileTime(); user=FileTime()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle),ctypes.byref(kernel),ctypes.byref(user)): return None
    def val(x): return (x.high<<32)|x.low
    return val(idle),val(kernel)+val(user)


def main():
    p=argparse.ArgumentParser(); p.add_argument('video',type=Path); p.add_argument('--mode',choices=('rapido','qualidade'),required=True)
    p.add_argument('--output',type=Path,required=True); p.add_argument('--threshold',type=int,default=70)
    a=p.parse_args()
    if not a.video.is_file(): p.error('arquivo inexistente')
    cmd=[sys.executable,'monitor.py',str(a.video.resolve()),'--authorized','--mode',a.mode,
         '--segment-seconds','60','--queue-size','4','--count','1','--threshold',str(a.threshold)]
    start=time.monotonic(); first=cpu_times(); peak=0; process=subprocess.Popen(cmd)
    while process.poll() is None:
        m=resource_metrics.memory_snapshot()
        if m: peak=max(peak,m['total_bytes']-m['available_bytes'])
        time.sleep(1)
    last=cpu_times(); cpu=None
    if first and last and last[1]>first[1]: cpu=round(100*(1-(last[0]-first[0])/(last[1]-first[1])),2)
    data={'mode':a.mode,'wall_seconds':round(time.monotonic()-start,2),'system_cpu_average_percent':cpu,
          'system_peak_used_bytes_sampled':peak or None,'exit_code':process.returncode,'command':cmd}
    a.output.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False),flush=True)
    return process.returncode


if __name__=='__main__': sys.exit(main())
