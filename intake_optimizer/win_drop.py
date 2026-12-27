"""Gezgin'den .xlsx bırakmak için Windows'un WM_DROPFILES desteği."""

import sys


def enable_drop(root, on_paths):
    """Bağlantıyı kapatan fonksiyonu döndürür. Diğer platformlarda None döner."""
    if sys.platform != "win32":
        return None
    import ctypes as ct
    from ctypes import wintypes as wt

    root.update_idletasks()
    user = ct.WinDLL("user32")
    shell = ct.WinDLL("shell32")
    controls = ct.WinDLL("comctl32")
    user.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    user.GetAncestor.restype = wt.HWND
    hwnd = user.GetAncestor(root.winfo_id(), 2)  # GA_ROOT, Tk'nin dış penceresi
    subclass = ct.WINFUNCTYPE(ct.c_ssize_t, wt.HWND, wt.UINT, ct.c_size_t,
                              ct.c_ssize_t, ct.c_size_t, ct.c_size_t)
    controls.SetWindowSubclass.argtypes = [wt.HWND, subclass, ct.c_size_t, ct.c_size_t]
    controls.RemoveWindowSubclass.argtypes = [wt.HWND, subclass, ct.c_size_t]
    controls.DefSubclassProc.argtypes = [wt.HWND, wt.UINT, ct.c_size_t, ct.c_ssize_t]
    controls.DefSubclassProc.restype = ct.c_ssize_t
    shell.DragAcceptFiles.argtypes = [wt.HWND, wt.BOOL]
    shell.DragQueryFileW.argtypes = [wt.HANDLE, wt.UINT, wt.LPWSTR, wt.UINT]
    shell.DragQueryFileW.restype = wt.UINT
    shell.DragFinish.argtypes = [wt.HANDLE]

    @subclass
    def window_proc(window, message, wparam, lparam, subclass_id, data):
        if message != 0x0233:  # WM_DROPFILES
            return controls.DefSubclassProc(window, message, wparam, lparam)
        try:
            paths = []
            for index in range(shell.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0)):
                size = shell.DragQueryFileW(wparam, index, None, 0) + 1
                buffer = ct.create_unicode_buffer(size)
                shell.DragQueryFileW(wparam, index, buffer, size)
                paths.append(buffer.value)
            root.after_idle(on_paths, paths)
        finally:
            shell.DragFinish(wparam)
        return 0

    if not controls.SetWindowSubclass(hwnd, window_proc, 1, 0):
        return None
    shell.DragAcceptFiles(hwnd, True)

    def detach():
        shell.DragAcceptFiles(hwnd, False)
        controls.RemoveWindowSubclass(hwnd, window_proc, 1)

    return detach
