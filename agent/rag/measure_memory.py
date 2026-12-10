"""Memory of the API process with model and index loaded, after one search. No LLM call.

Run from the repository root:  .venv\\Scripts\\python -m agent.rag.measure_memory
"""

import platform
import sys

MB = 1024 * 1024


def memory() -> dict[str, float]:
    """Resident memory of this process in MiB, now and at its peak."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                    "PrivateUsage",
                )
            ]

        counters = Counters(cb=ctypes.sizeof(Counters))
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.K32GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
        ]
        if not kernel32.K32GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            raise OSError("GetProcessMemoryInfo failed")
        return {
            "resident": counters.WorkingSetSize / MB,
            "resident peak": counters.PeakWorkingSetSize / MB,
            "private": counters.PrivateUsage / MB,
        }
    with open("/proc/self/status", encoding="ascii") as status:
        fields = dict(line.split(":", 1) for line in status)
    return {
        "resident": int(fields["VmRSS"].split()[0]) / 1024,
        "resident peak": int(fields["VmHWM"].split()[0]) / 1024,
    }


def _report(label: str) -> None:
    values = ", ".join(f"{name} {value:.0f} MiB" for name, value in memory().items())
    print(f"{label}: {values}")


def main() -> None:
    print(f"{platform.system()} {platform.release()}, Python {platform.python_version()}")
    _report("python only")
    from agent import api

    _report("api imported")
    agent = api.get_agent()
    agent.deps.retriever("Qual é o horário de atendimento?", "indefinida")
    _report("model and index loaded, after one search")


if __name__ == "__main__":
    main()
