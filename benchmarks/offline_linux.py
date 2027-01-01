"""Linux benchmark launcher: block network syscalls before importing the model."""
import ctypes
import errno
import runpy
import sys
lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
lib.seccomp_init.argtypes = [ctypes.c_uint32]
lib.seccomp_init.restype = ctypes.c_void_p
lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
lib.seccomp_load.argtypes = [ctypes.c_void_p]
lib.seccomp_release.argtypes = [ctypes.c_void_p]
ctx = lib.seccomp_init(0x7fff0000)
if not ctx:
    raise RuntimeError("Cannot initialize offline isolation")
try:
    for call in (b"socket", b"connect", b"sendto", b"sendmsg", b"sendmmsg"):
        number = lib.seccomp_syscall_resolve_name(call)
        if number < 0 or lib.seccomp_rule_add(ctx, 0x00050000|errno.EPERM, number, 0):
            raise RuntimeError("Cannot deny network syscall: "+call.decode())
    if lib.seccomp_load(ctx):
        raise RuntimeError("Cannot enforce offline isolation")
finally:
    lib.seccomp_release(ctx)
import socket
try:
    socket.socket(socket.AF_INET, socket.SOCK_STREAM)
except PermissionError:
    print("Verified: AF_INET socket creation denied by kernel", file=sys.stderr, flush=True)
else:
    raise RuntimeError("Offline isolation did not take effect")
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
