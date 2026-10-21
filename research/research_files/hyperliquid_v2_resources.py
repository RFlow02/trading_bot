"""Shared acquisition/offline resource guards. RSS is a soft stop, not a reservation."""
import sys,json


def rss_bytes():
    if sys.platform=='win32':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in
                ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage',
                 'QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
        info=Counters();info.cb=ctypes.sizeof(info)
        handle=ctypes.windll.kernel32.GetCurrentProcess;handle.restype=wintypes.HANDLE
        query=ctypes.windll.psapi.GetProcessMemoryInfo
        query.argtypes=(wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD);query.restype=wintypes.BOOL
        if not query(handle(),ctypes.byref(info),info.cb):raise OSError('RSS measurement unavailable')
        return info.WorkingSetSize
    import resource
    value=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform=='darwin' else value*1024


def check_rss(limits):
    if rss_bytes()>limits.max_rss_mib*1024*1024:raise ValueError('RESEARCH_RSS_SOFT_BUDGET')


def bounded_json_size(value,limit):
    size=0
    for chunk in json.JSONEncoder(allow_nan=False,sort_keys=True,separators=(',',':')).iterencode(value):
        size+=len(chunk.encode())
        if size>limit:raise ValueError('CAMPAIGN_EVIDENCE_BYTE_BUDGET')
    return size
