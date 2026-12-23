import contextlib
import importlib
import os
import platform
import sys


def linux(ID=None, VERSION_ID=None):
    if sys.platform != "linux":
        return False
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        release = {}
    if ID is None:
        return True
    if ID != release.get("ID"):
        return False
    if VERSION_ID is None:
        return True
    if VERSION_ID != release.get("VERSION_ID"):
        return False
    return True


def ubuntu(VERSION_ID=None):
    return linux("ubuntu", VERSION_ID)


def github():
    return os.environ.get("GITHUB_ACTIONS") == "true"


def azure():
    return os.environ.get("TF_BUILD") == "True"


def import_MPI():
    return importlib.import_module("mpi4py.MPI")


def has_datatype(datatype):
    MPI = import_MPI()
    if datatype == MPI.DATATYPE_NULL:
        return False
    windows = sys.platform == "win32"
    name, version = MPI.get_vendor()
    mpich = name in ("MPICH", "MVAPICH")
    impi = name == "Intel MPI"
    mpi_version = MPI.Get_version()
    abi_version = MPI.Get_abi_version()
    # https://github.com/pmodels/mpich/issues/7341
    if (mpich and mpi_version < (5, 0)) or (impi and version < (2021, 17, 0)):
        if datatype in (
            MPI.LOGICAL1,
            MPI.LOGICAL2,
            MPI.LOGICAL4,
            MPI.LOGICAL8,
            MPI.LOGICAL16,
            MPI.INTEGER16,
            MPI.REAL2,
            MPI.COMPLEX4,
            MPI.BFLOAT16_T,
        ):
            return False
    # TODO: report upstream
    if impi and version < (2021, 21, 0) and abi_version >= (1, 0):
        if datatype in (
            MPI.LOGICAL16,
            MPI.INTEGER16,
        ):
            if not windows:
                return False
        if datatype in (
            MPI.REAL2,
            MPI.COMPLEX4,
            MPI.FLOAT16_T,
            MPI.BFLOAT16_T,
        ):
            return False
    # MPI 5.0, Chapter 20, Section 20.4, page 848, line 22
    try:
        size = datatype.Get_size()
    except MPI.Exception as exc:
        if exc.Get_error_class() != MPI.ERR_TYPE:
            raise
        return False
    if size in (0, MPI.UNDEFINED):
        return False
    return True


def appnum():
    MPI = import_MPI()
    if MPI.APPNUM != MPI.KEYVAL_INVALID:
        return MPI.COMM_WORLD.Get_attr(MPI.APPNUM)
    return None


def singleton():
    MPI = import_MPI()
    return MPI.COMM_WORLD.Get_size() == 1 and all(
        os.environ.get(envvar) is None
        for envvar in (
            "PMI_SIZE",
            "PMI_RANK",
            "PMIX_NAMESPACE",
            "PMIX_RANK",
            "OMPI_COMM_WORLD_RANK",
            "OMPI_COMM_WORLD_SIZE",
        )
    )


def has_mpi_appnum():
    return appnum() is not None


def has_mpi_port():
    MPI = import_MPI()
    if MPI.get_vendor()[0] == "Intel MPI":
        i_mpi_spawn = os.environ.get("I_MPI_SPAWN")
        if i_mpi_spawn not in {"enable", "yes", "on", "1"}:
            return False
    try:
        port = MPI.Open_port()
    except MPI.Exception:
        return False
    try:
        MPI.Close_port(port)
    except MPI.Exception:
        return False
    return True


def disable_mpi_spawn():
    MPI = import_MPI()
    skip_spawn = os.environ.get("MPI4PY_TEST_SPAWN") in (
        "0",
        "n",
        "no",
        "off",
        "false",
    )
    if skip_spawn:
        return True
    macos = sys.platform == "darwin"
    windows = sys.platform == "win32"
    name, version = MPI.get_vendor()
    if name == "Open MPI":
        if version < (3, 0, 0):
            return True
        if version == (4, 0, 0):
            return True
        if version == (4, 0, 1) and macos:
            return True
        if version == (4, 0, 2) and macos:
            return True
        if (4, 1, 0) <= version < (4, 2, 0):
            if azure() or github():
                return True
    if name == "MPICH":
        if (3, 4, 0) <= version < (4, 0, 0):
            if macos:
                return True
        if version < (4, 1):
            if not has_mpi_appnum():
                return True
        if version < (4, 3):
            try:
                port = MPI.Open_port()
                MPI.Close_port(port)
            except MPI.Exception:
                return True
    if name == "Intel MPI":
        mpi4py = __import__("mpi4py")
        if mpi4py.rc.recv_mprobe:
            return True
        if MPI.COMM_WORLD.Get_size() > 1 and windows:
            return True
        if not has_mpi_port():
            return True
    if name == "Microsoft MPI":
        if version < (8, 1, 0):
            return True
        if has_mpi_appnum() is not None:
            return True
        if os.environ.get("PMI_APPNUM") is None:
            return True
    if name == "MVAPICH":
        if version < (3, 0, 0):
            return True
        if not has_mpi_appnum():
            return True
    if name == "MPICH2":
        if not has_mpi_appnum():
            return True
    if MPI.Get_version() < (2, 0):
        return True
    if any(map(sys.modules.get, ("cupy", "numba"))):
        return True
    #
    return False


@contextlib.contextmanager
def capture_stderr():
    stderr = sys.stderr
    stream = __import__("io").StringIO()
    sys.stderr = stream
    try:
        yield stream
    finally:
        sys.stderr = stderr


def setup_fortran_abi():
    MPI = import_MPI()
    if MPI.Get_version() < (5, 0):
        return

    unsupported = {
        "logical16",
        "integer16",
        "real2",
        "complex4",
    }

    info = MPI.Get_abi_fortran_info()
    if info == MPI.INFO_NULL:
        fabi = {}
        for typename, typesize in (
            ("character", 1),
            ("logical", 4),
            ("integer", 4),
            ("real", 4),
            ("double_precision", 8),
        ):
            fabi[f"mpi_{typename}_size"] = str(typesize)
        for typeclass, typesizes in (
            ("logical", (1, 2, 4, 8, 16)),
            ("integer", (1, 2, 4, 8, 16)),
            ("real", (2, 4, 8, 16)),
            ("complex", (4, 8, 16, 32)),
            ("double_complex", ("",)),
        ):
            for typesize in typesizes:
                typename = f"{typeclass}{typesize}"
                flag = typename not in unsupported
                fabi[f"mpi_{typename}_supported"] = repr(flag).lower()
        info = MPI.Info.Create(fabi)
        MPI.Set_abi_fortran_info(info)
    info.free()

    logical_size = 4
    if MPI.Get_abi_fortran_booleans(logical_size) is None:
        zero, one = b"\x00", b"\x01"
        if sys.byteorder == "little":
            logical_true = one + zero * (logical_size - 1)
        else:
            logical_true = zero * (logical_size - 1) + one
        logical_false = zero * logical_size
        MPI.Set_abi_fortran_booleans(
            logical_size,
            logical_true,
            logical_false,
        )
