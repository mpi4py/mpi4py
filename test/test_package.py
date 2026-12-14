import importlib
import io
import os
import pathlib
import sys
import typing
import unittest
import warnings
from unittest.mock import patch

import mpi4py

pkgdir = pathlib.Path(mpi4py.__file__).resolve().parent


class TestImport(unittest.TestCase):
    #
    #
    def testImportMPI(self):
        importlib.import_module("mpi4py.MPI")

    def testImportBench(self):
        importlib.import_module("mpi4py.bench")

    def testImportFutures(self):
        importlib.import_module("mpi4py.futures")
        importlib.import_module("mpi4py.futures.server")
        importlib.import_module("mpi4py.futures.__main__")

    def testImportRun(self):
        importlib.import_module("mpi4py.run")
        importlib.import_module("mpi4py.__main__")

    def testImportTyping(self):
        importlib.import_module("mpi4py.typing")

    def testImportUtil(self):
        importlib.import_module("mpi4py.util")
        importlib.import_module("mpi4py.util.dtlib")
        importlib.import_module("mpi4py.util.pkl5")
        importlib.import_module("mpi4py.util.pool")
        importlib.import_module("mpi4py.util.sync")

    def testImportMPIABI(self):
        importlib.import_module("mpi4py._mpiabi")


class TestDataFiles(unittest.TestCase):
    #
    #
    def testTyping(self):
        import importlib.machinery

        py_typed = pkgdir / "py.typed"
        self.assertTrue(py_typed.exists())
        suffixes = [
            *importlib.machinery.SOURCE_SUFFIXES,
            *importlib.machinery.EXTENSION_SUFFIXES,
        ]
        for root, _, files in os.walk(pkgdir):
            root = pathlib.Path(root)
            for fname in files:
                name, _, extra = fname.partition(".")
                suffix = f".{extra}"
                for entry in suffixes:
                    if suffix.endswith(entry):
                        pyi = root / f"{name}.pyi"
                        self.assertTrue(pyi.exists())
                        break

    def testCython(self):
        for pxd in [
            pkgdir / "__init__.pxd",
            pkgdir / "libmpi.pxd",
            pkgdir / "MPI.pxd",
        ]:
            self.assertTrue(pxd.exists())

    def testHeaders(self):
        for hdr in [
            pkgdir / "MPI.h",
            pkgdir / "MPI_api.h",
            pkgdir / "include" / "mpi4py" / "pycapi.h",
            pkgdir / "include" / "mpi4py" / "mpi4py.h",
            pkgdir / "include" / "mpi4py" / "mpi4py.i",
        ]:
            self.assertTrue(hdr.exists())


class TestMPIABI(unittest.TestCase):
    #

    def setUp(self):
        module = importlib.import_module("mpi4py.MPI")
        self.mpiabi: typing.Any = importlib.import_module("mpi4py._mpiabi")
        self.sentinel = getattr(self.mpiabi._discover, "mpiabi", None)
        self.savedstate = (
            self.mpiabi.MPIABI,
            self.mpiabi.MPILIB,
            self.mpiabi.MPILIB_PATH,
            self.mpiabi.MPILIB_MODE,
        )
        if os.name == "posix":
            self.dlname = module.__file__
        else:
            abiver = module.Get_abi_version()
            vendor = module.get_vendor()[0]
            if abiver >= (1, 0):
                self.dlname = "mpi_abi.dll"
            elif vendor == "Intel MPI":
                self.dlname = "impi.dll"
            elif vendor == "Microsoft MPI":
                self.dlname = "msmpi.dll"

    def tearDown(self):
        self.mpiabi._registry.pop("mpi4py.xyz", None)
        if self.sentinel is not None:
            self.mpiabi._discover.mpiabi = self.sentinel
        elif hasattr(self.mpiabi._discover, "mpiabi"):
            del self.mpiabi._discover.mpiabi
        (
            self.mpiabi.MPIABI,
            self.mpiabi.MPILIB,
            self.mpiabi.MPILIB_PATH,
            self.mpiabi.MPILIB_MODE,
        ) = self.savedstate
        del self.mpiabi

    def testGetFromMPIABI(self):
        mpiabi = self.mpiabi
        dlname = self.dlname
        mpilib = mpiabi._ctypes_load_mpilib(dlname)
        string = mpiabi._ctypes_query_mpiabi(mpilib)
        try:
            dlname = mpiabi._mpiabi_library(string)
            mpilib = mpiabi._ctypes_load_mpilib(dlname)
            string = mpiabi._ctypes_query_mpiabi(mpilib)
        except RuntimeError:
            return
        mpiabi._discover.mpiabi = None
        mpiabi.MPIABI = string
        result = mpiabi._discover()
        self.assertEqual(result, string)

    def testGetFromMPILIB(self):
        mpiabi = self.mpiabi
        dlname = self.dlname
        mpiabi._discover.mpiabi = None
        mpiabi.MPILIB = dlname
        result = mpiabi._discover()
        expected = {"mpiabi", "mpich", "openmpi", "impi", "msmpi"}
        self.assertIn(result, expected)

    def testNormalizeMPIABI(self):
        mpiabi = self.mpiabi
        posix = os.name == "posix"
        for string, expected in (
            ("mpiabi", "mpiabi"),
            ("MPICH", "mpich" if posix else "impi"),
            ("I_MPI", "mpich" if posix else "impi"),
            ("Open MPI", "openmpi"),
            ("OPEN-MPI", "openmpi"),
            ("", ""),
        ):
            result = mpiabi._normalize_mpiabi(string)
            self.assertEqual(result, expected)
        expected = {"posix": "mpich", "nt": "impi"}
        for os_name in expected.keys():
            with patch("os.name", os_name):
                for string in expected.values():
                    result = mpiabi._normalize_mpiabi(string)
                    self.assertEqual(result, expected[os.name])

    def testLoadQueryMPILIB(self):
        mpiabi = self.mpiabi
        dlname = self.dlname
        mpilib = mpiabi._ctypes_load_mpilib(dlname)
        result = mpiabi._ctypes_query_mpiabi(mpilib)
        expected = set(mpiabi._MPIABI_LIBRARY.keys())
        self.assertIn(result, expected)

    def testRegisterLookup(self):
        mpiabi = self.mpiabi
        for abiname in ("mpiabi1", "mpiabi2", ""):
            mpiabi._discover.mpiabi = abiname
            result = mpiabi._lookup("mpi4py.xyz")
            self.assertIsNone(result)
            mpiabi._register("mpi4py.xyz", abiname)
            mpiabi._register("mpi4py.xyz", abiname)
            result = mpiabi._lookup("mpi4py.xyz")
            self.assertEqual(result, abiname)

    def testFinder(self):
        mpiabi = self.mpiabi
        finder = mpiabi._finder
        registry = mpiabi._registry
        if finder not in sys.meta_path:
            mpiabi._install_finder()
            mpiabi._install_finder()
            self.assertIs(finder, sys.meta_path.pop())
        if "mpi4py.MPI" not in registry:
            mpiabi._discover.mpiabi = ""
            mpiabi._register("mpi4py.MPI", "")
        spec = finder.find_spec("mpi4py.MPI", mpi4py.__path__)
        if mpiabi._discover.mpiabi == "":
            del mpiabi._discover.mpiabi
            del registry["mpi4py.MPI"]
        self.assertIsNotNone(spec)
        #
        spec = finder.find_spec("mpi4py.xyz", mpi4py.__path__)
        self.assertIsNone(spec)
        mpiabi._discover.mpiabi = ""
        mpiabi._register("mpi4py.xyz", "")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            spec = finder.find_spec("mpi4py.xyz", mpi4py.__path__)
            self.assertIsNone(spec)
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with self.assertRaises(RuntimeWarning):
                finder.find_spec("mpi4py.xyz", mpi4py.__path__)

    def testVerboseInfo(self):
        mpiabi = self.mpiabi
        message = "@message@"
        output = f"# [{mpiabi.__name__}] {message}\n"
        stderr = io.StringIO()
        with patch("sys.stderr", stderr):
            mpiabi._verbose_info(message, verbosity=-1)
            self.assertEqual(stderr.getvalue(), output)

    def testDLOpen(self):
        mpiabi = self.mpiabi
        site = __import__("site")
        rtldflags = {
            flag: getattr(os, flag, 1 << i)
            for i, flag in enumerate((
                "RTLD_LAZY",
                "RTLD_NOW",
                "RTLD_LOCAL",
                "RTLD_GLOBAL",
            ))
        }
        with patch.dict(sys.modules, {"site": None}):
            path = mpiabi._site_prefixes()
            self.assertEqual(path, [])
        with (
            patch("sys.exec_prefix", "foo"),
            patch("sys.base_exec_prefix", "bar"),
        ):
            path = mpiabi._site_prefixes()
            self.assertIn(sys.exec_prefix, path)
        with patch("site.ENABLE_USER_SITE", True):
            path = mpiabi._site_prefixes()
            self.assertIn(site.USER_BASE, path)
        with patch("site.ENABLE_USER_SITE", False):
            path = mpiabi._site_prefixes()
            self.assertNotIn(site.USER_BASE, path)
        with patch("site.PREFIXES", [sys.base_exec_prefix]):
            path = mpiabi._site_prefixes()
            self.assertIn(sys.base_exec_prefix, path)
        with patch("site.PREFIXES", []):
            path = mpiabi._site_prefixes()
            self.assertNotIn(sys.base_exec_prefix, path)
        user = pathlib.Path("~")
        home = user.expanduser()
        pathlist = [os.fspath(user / d) for d in ("abc", "xyz")]
        expected = [os.fspath(home / d) for d in ("abc", "xyz")]
        path = mpiabi._dlopen_path(pathlist)
        self.assertEqual(path, expected)
        path = mpiabi._dlopen_path(os.pathsep.join(pathlist))
        self.assertEqual(path, expected)
        for os_name, sys_platform in (
            ("posix", "linux"),
            ("posix", "freebsd"),
            ("posix", "darwin"),
            ("nt", "win32"),
        ):
            with (
                patch("os.name", os_name),
                patch("sys.platform", sys_platform),
                patch.multiple("os", create=True, **rtldflags),  # ty: ignore
            ):
                rpath = "@rpath" if sys.platform == "darwin" else ""
                path = mpiabi._dlopen_path()
                self.assertIsInstance(path, list)
                path = mpiabi._dlopen_path([])
                self.assertEqual(path, [rpath])
                path = mpiabi._dlopen_path("")
                self.assertEqual(path, [rpath])
                self.assertIn(rpath, path)
                pathseq = ("a", "b", "a", "b")
                pathstr = os.pathsep.join(pathseq)
                path = mpiabi._dlopen_path(pathseq)
                self.assertEqual(path, ["a", "b"])
                path = mpiabi._dlopen_path(pathstr)
                self.assertEqual(path, ["a", "b"])
                default_mode = mpiabi._dlopen_mode()
                modetype = int if os.name == "posix" else type(None)
                self.assertIsInstance(default_mode, modetype)
                mode = mpiabi._dlopen_mode("")
                self.assertEqual(mode, default_mode)
                string = "\t, RTLD_LAZY | LOCAL ; LAZY : RTLD_LOCAL\n"
                mode = mpiabi._dlopen_mode(string)
                if os.name == "nt":
                    self.assertEqual(mode, default_mode)
                if os.name == "posix":
                    self.assertEqual(mode, os.RTLD_LAZY | os.RTLD_LOCAL)
                    mode = mpiabi._dlopen_mode(42)
                    self.assertEqual(mode, 42)
                    with self.assertRaises(AttributeError):
                        mpiabi._dlopen_mode("RTLD__FOOBAR__")
                mpiabi._dlopen_filename("foo")
                mpiabi._dlopen_filename("foo", 0)
        with (
            patch("os.name", "nt"),
            patch("sys.platform", "win32"),
            patch("os.environ", {}),
        ):
            env = os.environ
            prefix = "/c/opt/impi"
            bindir = os.path.join(prefix, "bin")  # noqa: PTH118
            env["I_MPI_ROOT"] = prefix
            path = mpiabi._dlopen_path()
            self.assertIn(bindir, path)
            env.clear()
            prefix = "/c/opt/msmpi"
            bindir = os.path.join(prefix, "bin")  # noqa: PTH118
            env["MSMPI_ROOT"] = prefix
            path = mpiabi._dlopen_path()
            self.assertIn(bindir, path)
            env.clear()
            env["MSMPI_BIN"] = bindir
            path = mpiabi._dlopen_path()
            self.assertIn(bindir, path)
            env.clear()


if __name__ == "__main__":
    unittest.main()
