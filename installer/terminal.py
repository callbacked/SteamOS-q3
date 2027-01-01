"""SteamOS's terminal over the headset's USB cable: its serial port. Works without network and without the desktop's window. Needs nothing installed."""
import os
import sys
import threading
import time

ADDRESS, V4, DOOR = "fe80::51:33ff:fe00:1", "10.86.200.233", 10812   # where the desktop's window finds the headset
LEAVE = b"\x1d"   # Ctrl+]


def desktop_answers(seconds=0.5):
    """Does the headset's desktop answer over the cable's network? The window on the PC needs that."""
    import socket
    for family, place in [(socket.AF_INET, (V4, DOOR))] + [(socket.AF_INET6, (ADDRESS, DOOR, 0, index)) for index, _ in socket.if_nameindex()]:
        with socket.socket(family, socket.SOCK_STREAM) as link:
            link.settimeout(seconds)
            try:
                link.connect(place)
                return True
            except OSError:
                pass
    return False


def windows_ports(entries):
    """The headset's ports from Windows's list of devices: [(hardware id, port)]. It calls itself a Linux gadget (1D6B)."""
    return [port for name, port in entries if "VID_1D6B" in name.upper() or "VID_0525" in name.upper()]


if sys.platform == "win32":
    import ctypes
    import msvcrt
    import winreg
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    for name in ("ReadFile", "WriteFile"):
        getattr(kernel, name).argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    for name in ("GetCommState", "SetCommState", "SetCommTimeouts"):
        getattr(kernel, name).argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.EscapeCommFunction.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    KEYS = {"H": b"\x1b[A", "P": b"\x1b[B", "M": b"\x1b[C", "K": b"\x1b[D", "G": b"\x1b[H", "O": b"\x1b[F", "S": b"\x1b[3~"}

    def ports():
        present, found = set(), []
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
                present = {winreg.EnumValue(key, number)[1] for number in range(winreg.QueryInfoKey(key)[1])}
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\USB") as usb:
                for number in range(winreg.QueryInfoKey(usb)[0]):
                    name = winreg.EnumKey(usb, number)
                    with winreg.OpenKey(usb, name) as device:
                        for one in range(winreg.QueryInfoKey(device)[0]):
                            try:
                                with winreg.OpenKey(device, winreg.EnumKey(device, one) + r"\Device Parameters") as more:
                                    found.append((name, winreg.QueryValueEx(more, "PortName")[0]))
                            except OSError:
                                pass
        except OSError:
            pass
        return [port for port in windows_ports(found) if port in present]

    class Port:
        def __init__(self, name):
            self.handle = kernel.CreateFileW("\\\\.\\" + name, 0xC0000000, 0, None, 3, 0, None)
            if self.handle in (None, wintypes.HANDLE(-1).value):
                raise OSError(f"{name} cannot be opened, another program may be using it")
            state = (ctypes.c_ubyte * 28)()
            state[0] = 28
            kernel.GetCommState(self.handle, state)
            state[4:8] = (115200).to_bytes(4, "little")
            state[18:21] = bytes([8, 0, 0])
            kernel.SetCommState(self.handle, state)
            kernel.SetCommTimeouts(self.handle, (wintypes.DWORD * 5)(20, 0, 50, 0, 2000))
            kernel.EscapeCommFunction(self.handle, 5)   # DTR: somebody is listening

        def read(self):
            held, count = ctypes.create_string_buffer(4096), wintypes.DWORD()
            if not kernel.ReadFile(self.handle, held, 4096, ctypes.byref(count), None):
                raise OSError("the headset is gone")
            return held.raw[:count.value]

        def write(self, data):
            count = wintypes.DWORD()
            if not kernel.WriteFile(self.handle, data, len(data), ctypes.byref(count), None):
                raise OSError("the headset is gone")

        def close(self):
            kernel.CloseHandle(self.handle)

    class Keys:
        def __enter__(self):
            os.system("")   # switches the colours on
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            if not msvcrt.kbhit():
                time.sleep(0.02)
                return b""
            key = msvcrt.getwch()
            return KEYS.get(msvcrt.getwch(), b"") if key in "\0\xe0" else b"\x7f" if key == "\b" else key.encode("utf-8", "ignore")
else:
    import glob
    import select
    import termios
    import tty

    def ports():
        if sys.platform == "darwin":      # a Mac names the port after the gadget's USB serial number
            found = sorted(glob.glob("/dev/cu.usbmodem*"))
            return [path for path in found if "steamos" in path.lower()] or found
        return [os.path.realpath(path) for path in sorted(glob.glob("/dev/serial/by-id/*")) if "gadget" in path.lower() or "steamos" in path.lower()] or sorted(glob.glob("/dev/ttyACM*"))

    class Port:
        def __init__(self, name):
            try:
                self.file = os.open(name, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            except PermissionError:
                raise OSError(f"no permission for {name}. Run it with sudo, or join its group (dialout or uucp) and sign in again") from None
            tty.setraw(self.file)
            state = termios.tcgetattr(self.file)
            state[4] = state[5] = termios.B115200
            termios.tcsetattr(self.file, termios.TCSANOW, state)

        def read(self):
            return os.read(self.file, 4096) if select.select([self.file], [], [], 0.05)[0] else b""

        def write(self, data):
            while data:
                select.select([], [self.file], [], 2)
                data = data[os.write(self.file, data):]

        def close(self):
            os.close(self.file)

    class Keys:
        def __enter__(self):
            self.old = termios.tcgetattr(0)
            tty.setraw(0)
            return self

        def __exit__(self, *_):
            termios.tcsetattr(0, termios.TCSADRAIN, self.old)

        def read(self):
            return os.read(0, 1024) if select.select([0], [], [], 0.05)[0] else b""


def talk(port, keys, out):
    """Until Ctrl+] or the headset is gone. Nothing of it is saved."""
    over = []

    def show():
        try:
            while not over:
                data = port.read()
                if data:
                    out.write(data)
                    out.flush()
        except OSError as problem:
            over.append(str(problem))
    reader = threading.Thread(target=show, daemon=True)
    reader.start()
    port.write(b"\r")
    while not over:
        typed = keys.read()
        if LEAVE in typed:
            over.append("closed")
        elif typed:
            try:
                port.write(typed)
            except OSError as problem:
                over.append(str(problem))
    reader.join(1)
    return over[0]


def open_terminal(name=None):
    found = [name] if name else ports()
    if not found:
        raise ValueError("no SteamOS terminal on any USB port. SteamOS has to be running, and the cable has to be a data cable.")
    port = Port(found[0])
    print(f"SteamOS's terminal ({found[0]}). Ctrl+] closes it. Type: wifi   to choose a Wi-Fi network.\n")
    try:
        with Keys() as keys:
            return talk(port, keys, sys.stdout.buffer)
    finally:
        port.close()
