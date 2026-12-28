"""Policy applied inside the isolated game process, before loading the engine."""
import ctypes
import dis
import errno
from types import CodeType


def check_player_code(code: CodeType) -> None:
    """Reject private attribute access, including in nested functions, before execution.

    This is a language rule with a useful diagnostic. Process isolation is enforced
    independently of Python bytecode or how an engine loads a particular bot.
    """
    # Most player functions contain only ordinary arithmetic and public API calls.
    if any(n.startswith("_") or n in _INDIRECT for n in code.co_names):
        _check_names(code)
    for value in code.co_consts:
        if isinstance(value, CodeType):
            check_player_code(value)


_INDIRECT = {"__builtins__", "__import__", "getattr", "setattr", "delattr", "vars", "globals", "locals"}


def _check_names(code: CodeType) -> None:
    for op in dis.get_instructions(code):
        if not isinstance(op.argval, str):
            continue
        name = op.argval
        private = op.opname in {
            "LOAD_ATTR", "LOAD_METHOD", "STORE_ATTR", "DELETE_ATTR", "IMPORT_FROM",
        } and name.startswith("_")
        indirect = op.opname in {"LOAD_NAME", "LOAD_GLOBAL"} and name in _INDIRECT
        if private or indirect:
            exc = PermissionError("Доступ к служебным атрибутам Python запрещён")
            exc.lineno = op.positions.lineno
            raise exc


# Only the engine child is filtered. Its parent still needs to enforce the
# wall-clock deadline. Resolve native syscall numbers on both arm64 and amd64.
_ALLOWED = """
    read readv pread64 write writev pwrite64 close lseek fstat newfstatat stat lstat statx
    open openat access faccessat faccessat2 getcwd readlink readlinkat getdents64
    unlink unlinkat ftruncate fcntl ioctl dup dup2 dup3
    brk mmap mprotect munmap mremap madvise
    clock_gettime clock_getres gettimeofday time times getrusage getitimer setitimer
    rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack restart_syscall
    getpid gettid getuid geteuid getgid getegid getrandom
    futex sched_yield exit exit_group
""".split()


# Only the trusted judge can wait for and reap the children it owns.
_JUDGE = "poll ppoll wait4 kill".split()
# After preloading the game and permitted imports a bot needs no filesystem,
# process control, descriptor manipulation or network operations.
_BOT = """
    read write close brk mmap mprotect munmap mremap madvise
    clock_gettime clock_getres gettimeofday time times getrusage getitimer setitimer
    rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack restart_syscall
    getpid gettid getrandom futex sched_yield exit exit_group
""".split()


def restrict_game_process(*, judge=False, bot=False, preload=False) -> None:
    """Install a default-deny seccomp filter. A setup failure aborts the run."""
    lib = ctypes.CDLL("libseccomp.so.2")
    ptr, integer, uint = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint
    lib.seccomp_init.argtypes = [uint]
    lib.seccomp_init.restype = ptr
    lib.seccomp_release.argtypes = [ptr]
    lib.seccomp_release.restype = None
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add.argtypes = [ptr, uint, integer, uint]
    lib.seccomp_load.argtypes = [ptr]
    deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO
    allow = 0x7FFF0000  # SCMP_ACT_ALLOW
    ctx = lib.seccomp_init(deny)
    if not ctx:
        raise RuntimeError("Cannot initialize game seccomp filter")
    try:
        allowed = _BOT if bot else _ALLOWED + (_JUDGE if judge else [])
        if preload:
            allowed = allowed + ["prctl", "seccomp"]
        for name in allowed:
            nr = lib.seccomp_syscall_resolve_name(name.encode("ascii"))
            if nr < 0:  # No native syscall with this name on this architecture.
                continue
            if lib.seccomp_rule_add(ctx, allow, nr, 0) != 0:
                raise RuntimeError(f"Cannot configure game seccomp rule for {name}")
        if lib.seccomp_load(ctx) != 0:
            raise RuntimeError("Cannot activate game seccomp filter")
    finally:
        lib.seccomp_release(ctx)
