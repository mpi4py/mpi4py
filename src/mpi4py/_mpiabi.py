# Author:  Lisandro Dalcin
# Contact: dalcinl@gmail.com
"""Support for MPI ABI."""

import importlib.machinery
import importlib.util
import os
import sys
import warnings

MPIABI = None  # type: str | None
MPILIB = None  # type: str | list[str] | None
MPILIB_PATH = None  # type: str| list[str] | None
MPILIB_MODE = None  # type: int | None

if os.name == "posix":  # pragma: no branch
    _MPIABI_LIBRARY = {
        "mpich": ("mpi", 12),
        "openmpi": ("mpi", 40),
        "mpiabi": ("mpi_abi", 1),
    }
else:  # pragma: no cover
    _MPIABI_LIBRARY = {
        "impi": ("impi", None),
        "msmpi": ("msmpi", None),
        "mpiabi": ("mpi_abi", None),
    }


def _verbose_info(message, verbosity=1):
    if sys.flags.verbose >= verbosity:
        print(f"# [{__name__}] {message}", file=sys.stderr)


def _site_prefixes():
    prefixes = []
    site = sys.modules.get("site")
    if site is not None:  # pragma: no cover
        if sys.exec_prefix != sys.base_exec_prefix:
            venv_base = sys.exec_prefix
            prefixes.append(venv_base)
        if site.ENABLE_USER_SITE:
            user_base = os.path.abspath(site.USER_BASE)
            prefixes.append(user_base)
        if sys.base_exec_prefix in site.PREFIXES:
            system_base = sys.base_exec_prefix
            prefixes.append(system_base)
    return prefixes


def _dlopen_path(default=None):
    runpath = []

    def add_rpath(*directory):
        path = os.path.join(*directory)
        if sys.platform == "darwin":
            path = path or "@rpath"
        if path not in runpath:
            runpath.append(path)

    def add_rpath_prefix(prefix):
        if os.name == "posix":
            if prefix != "/usr":  # pragma: no branch
                add_rpath(prefix, "lib")
        else:
            add_rpath(prefix, "DLLs")
            add_rpath(prefix, "Library", "bin")

    if default is not None:
        if isinstance(default, (str, bytes, os.PathLike)):
            entries = os.fsdecode(default).split(os.pathsep)
        else:
            entries = list(map(os.fsdecode, default)) or [""]
        for entry in entries:
            add_rpath(entry)
        return runpath

    for prefix in _site_prefixes():
        add_rpath_prefix(prefix)

    add_rpath("")

    if os.name == "nt":
        impi_root = os.environ.get("I_MPI_ROOT")
        impi_library_kind = os.environ.get("I_MPI_LIBRARY_KIND") or "release"
        msmpi_bin = os.environ.get("MSMPI_BIN")
        if not msmpi_bin:
            msmpi_root = os.environ.get("MSMPI_ROOT")
            if msmpi_root:
                msmpi_bin = os.path.join(msmpi_root, "bin")
        if impi_root:
            add_rpath(impi_root, "bin", "mpi", impi_library_kind)
            add_rpath(impi_root, "bin", impi_library_kind)
            add_rpath(impi_root, "bin")
        if msmpi_bin:
            add_rpath(msmpi_bin)

    if sys.platform == "darwin":
        add_rpath("/usr/local/lib")
        add_rpath("/opt/homebrew/lib")
        add_rpath("/opt/local/lib")

    return runpath


def _dlopen_mode(default=None):

    def string_to_mode(string):
        table = {ord(c): " " for c in "|,;:"}
        modes = string.translate(table).split()
        mode = 0
        for entry in modes:
            name = entry.upper().removeprefix("RTLD_")
            mode |= getattr(os, f"RTLD_{name}")
        return mode if modes else None

    if isinstance(default, str):
        default = string_to_mode(default)
    if default is not None:
        return default
    if sys.platform == "linux":
        return os.RTLD_LAZY | os.RTLD_LOCAL
    if sys.platform == "darwin":
        return os.RTLD_LAZY | os.RTLD_GLOBAL
    if os.name == "posix":
        return os.RTLD_LAZY | os.RTLD_LOCAL
    return None


def _dlopen_filename(libname, version=None):
    suffix = f".{version}" if version is not None else ""
    if sys.platform == "darwin":
        template = "lib{}{}.dylib"
    elif os.name == "posix":
        template = "lib{}.so{}"
    else:
        template = "{}.dll"
    return template.format(libname, suffix)


def _ctypes_load_mpilib(dlname=None, path=None, mode=None):  # pragma: no cover
    # pylint: disable=too-many-statements
    ct = __import__("ctypes")

    def dlopen_mpi(name, mode=None):
        if mode is None:
            mode = ct.DEFAULT_MODE
        _verbose_info(f"trying to dlopen {name or sys.executable!r}")
        lib = ct.CDLL(name, mode)
        _ = lib.MPI_Get_version
        _verbose_info(f"MPI library from {name!r}")
        if name is not None and sys.platform == "linux":
            if hasattr(lib, "I_MPI_Check_image_status"):
                if os.path.basename(name) != name:
                    dlopen_impi_libfabric(os.path.dirname(name), mode)
        if name is not None and os.name == "nt":
            if os.path.basename(name).lower() in {"mpi_abi.dll", "impi.dll"}:
                if os.path.basename(name) != name:
                    dlopen_impi_libfabric(os.path.dirname(name), mode)
        return lib

    def search_impi_libfabric(rootdir):
        if sys.platform == "linux":
            libdir = "lib"
            suffix = ".so.1"
        else:
            libdir = "bin"
            suffix = ".dll"
        for subdir in (
            ("..", "..", "libfabric", "latest", libdir),
            ("opt", "mpi", "libfabric", libdir),
            ("libfabric", libdir),
            ("libfabric",),
            (libdir, "libfabric"),
            (libdir,),
        ):
            ofi_libdir = os.path.join(rootdir, *subdir)
            ofi_filename = os.path.join(ofi_libdir, f"libfabric{suffix}")
            if os.path.isfile(ofi_filename):
                return ofi_filename
        return None

    def dlopen_impi_libfabric(libdir, mode):
        ofi_library = os.environ.get("I_MPI_OFI_LIBRARY") or None
        if ofi_library is None:
            ofi_library_internal = os.environ.get(
                "I_MPI_OFI_LIBRARY_INTERNAL", ""
            ).lower() not in {"0", "no", "off", "false", "disable"}
            ofi_required = os.environ.get("I_MPI_FABRICS") != "shm"
            if not (ofi_library_internal and ofi_required):
                return None
            rootdir = os.path.dirname(libdir)
            if os.path.basename(rootdir).lower() in {"release", "debug"}:
                rootdir = os.path.dirname(rootdir)
            ofi_library = search_impi_libfabric(rootdir)
        if ofi_library is None:
            return None
        if "FI_PROVIDER_PATH" not in os.environ:
            ofi_libdir = os.path.dirname(ofi_library)
            ofi_prov = os.path.join(ofi_libdir, "prov")
            ofi_path = ofi_prov if os.path.isdir(ofi_prov) else ofi_libdir
            os.environ["FI_PROVIDER_PATH"] = ofi_path
        _verbose_info(f"trying to dlopen {ofi_library!r}")
        lib = ct.CDLL(ofi_library, mode)
        _ = lib.fi_getinfo
        _verbose_info(f"OFI library from {ofi_library!r}")
        return lib

    def mpilib_basenames():
        if os.name == "posix":
            yield _dlopen_filename("mpi")
        for libname, version in _MPIABI_LIBRARY.values():
            yield _dlopen_filename(libname, version)

    def mpilib_filenames(filename, path):
        if filename is None:
            filenames = list(mpilib_basenames())
        elif isinstance(filename, (str, bytes, os.PathLike)):
            filenames = os.fsdecode(filename).split(os.pathsep)
        else:
            filenames = list(map(os.fsdecode, filename))
        seen = set()
        for directory in path:
            for location in filenames:
                if os.path.basename(location) == location:
                    location = os.path.join(directory, location)
                location = os.path.expandvars(location)
                location = os.path.expanduser(location)
                if location not in seen:
                    seen.add(location)
                    yield location

    if os.name == "posix":
        try:
            return dlopen_mpi(None)
        except (OSError, AttributeError):
            pass
    path = _dlopen_path(path)
    mode = _dlopen_mode(mode)
    errors = ["cannot load MPI library"]
    for filename in mpilib_filenames(dlname, path):
        try:
            return dlopen_mpi(filename, mode)
        except OSError as exc:
            errors.append(str(exc))
        except AttributeError as exc:
            errors.append(str(exc))
    raise RuntimeError("\n".join(errors))


def _ctypes_query_mpiabi(mpilib):
    abi_get_version = getattr(mpilib, "MPI_Abi_get_version", None)
    if abi_get_version:  # pragma: no cover
        ct = __import__("ctypes")
        abi_get_version.restype = ct.c_int
        abi_get_version.argtypes = [ct.POINTER(ct.c_int)] * 2
        abi_major, abi_minor = ct.c_int(0), ct.c_int(0)
        ierr = abi_get_version(ct.byref(abi_major), ct.byref(abi_minor))
        if ierr:  # pragma: no cover
            message = f"MPI_Abi_get_version [ierr={ierr}]"
            raise RuntimeError(message)
        if abi_major.value > 0:
            return "mpiabi"
    if os.name == "posix":  # pragma: no branch
        openmpi = hasattr(mpilib, "ompi_mpi_comm_self")
        mpiabi = "openmpi" if openmpi else "mpich"
    else:  # pragma: no cover
        msmpi = hasattr(mpilib, "MSMPI_Get_version")
        mpiabi = "msmpi" if msmpi else "impi"
    return mpiabi


def _normalize_mpiabi(mpiabi):
    table = {ord(c): "" for c in " -_"}
    mpiabi = mpiabi.translate(table).lower()
    if os.name == "posix":
        if mpiabi == "impi":
            mpiabi = "mpich"
    else:
        if mpiabi == "mpich":
            mpiabi = "impi"
    return mpiabi


def _mpiabi_library(mpiabi):
    mpiabi = _normalize_mpiabi(mpiabi)
    libname, version = _MPIABI_LIBRARY[mpiabi]
    return _dlopen_filename(libname, version)


def _get_mpiabi():
    mpiabi = vars(_get_mpiabi).get("mpiabi")
    if mpiabi is not None:
        return mpiabi
    mpiabi = MPIABI or os.environ.get("MPI4PY_MPIABI")
    dlname = MPILIB or os.environ.get("MPI4PY_MPILIB")
    dlname = dlname or os.environ.get("MPI4PY_LIBMPI")
    if mpiabi and not dlname:
        dlname = _mpiabi_library(mpiabi)
    path = MPILIB_PATH or os.environ.get("MPI4PY_MPILIB_PATH")
    mode = MPILIB_MODE or os.environ.get("MPI4PY_MPILIB_MODE")
    mpilib = _ctypes_load_mpilib(dlname, path, mode)
    mpiabi = _ctypes_query_mpiabi(mpilib)
    vars(_get_mpiabi)["mpiabi"] = mpiabi
    return mpiabi


try:
    _lock = __import__("_thread").RLock()
except ImportError:  # pragma: no cover
    _lock = __import__("threading").RLock()


_registry = {}  # type: dict[str, list[str]]


def _register(module, mpiabi):
    with _lock:
        mpiabi = _normalize_mpiabi(mpiabi)
        registered = _registry.setdefault(module, [])
        if mpiabi not in registered:
            registered.append(mpiabi)


def _get_mpiabi_suffix(module):
    with _lock:
        if module not in _registry:
            return None
        mpiabi = _get_mpiabi()
        if mpiabi not in _registry[module]:
            return None
        return f".{mpiabi}" if mpiabi else ""


class _Finder:
    """MPI ABI-aware extension module finder."""

    # pylint: disable=too-few-public-methods
    @classmethod
    def find_spec(cls, fullname, path, target=None):  # noqa: ARG003
        """Find MPI ABI extension module spec."""
        # pylint: disable=unused-argument
        mpiabi_suffix = _get_mpiabi_suffix(fullname)
        if mpiabi_suffix is None:
            return None
        _verbose_info(f"MPI ABI extension module: {fullname!r}")
        _verbose_info(f"MPI ABI extension suffix: {mpiabi_suffix!r}")
        ext_name = fullname.rpartition(".")[2]
        extension_suffixes = importlib.machinery.EXTENSION_SUFFIXES
        spec_from_file_location = importlib.util.spec_from_file_location
        for directory in path:
            for ext_suffix in extension_suffixes:
                filename = f"{ext_name}{mpiabi_suffix}{ext_suffix}"
                location = os.path.join(directory, filename)
                if os.path.isfile(location):
                    return spec_from_file_location(fullname, location)
        warnings.warn(
            f"unsupported MPI ABI {mpiabi_suffix[1:]!r}",
            category=RuntimeWarning,
            stacklevel=2,
        )
        return None


def _install_finder():
    with _lock:
        if _Finder not in sys.meta_path:
            sys.meta_path.append(_Finder)
