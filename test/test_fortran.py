import struct

import mpitestutil as testutil
import mpiunittest as unittest

from mpi4py import MPI


class TestFortran(unittest.TestCase):
    #
    def testGetFortranInfo(self):
        info = MPI.Get_abi_fortran_info()
        if info == MPI.INFO_NULL:
            return
        for typename in (
            "logical",
            "integer",
            "real",
            "double_precision",
        ):
            with self.subTest(typename=typename):
                key = f"mpi_{typename}_size"
                sizestr = info.Get(key)
                self.assertIsNotNone(sizestr)
                datatype = getattr(MPI, typename.upper())
                if testutil.has_datatype(datatype):
                    assert sizestr is not None
                    self.assertEqual(datatype.Get_size(), int(sizestr))
        str2bool = {"true": True, "false": False}
        for typeclass, typesizes in (
            ("logical", (1, 2, 4, 8, 16)),
            ("integer", (1, 2, 4, 8, 16)),
            ("real", (2, 4, 8, 16)),
            ("complex", (4, 8, 16, 32)),
            ("double_complex", ("",)),
        ):
            for typesize in typesizes:
                typename = f"{typeclass}{typesize}"
                datatype = getattr(MPI, typename.upper())
                if unittest.is_mpi("impi"):
                    if typename in {"real2", "complex4"}:
                        if datatype == MPI.DATATYPE_NULL:
                            continue
                with self.subTest(typename=typename):
                    key = f"mpi_{typename}_supported"
                    supported = info.Get(key)
                    assert supported is not None
                    self.assertIn(supported, ("true", "false"))
                    self.assertEqual(
                        testutil.has_datatype(datatype),
                        str2bool[supported],
                    )
        info.Free()

    def testGetFortranBooleans(self):
        intcodes = {struct.calcsize(tc): tc for tc in "bhilq"}
        for size in (1, 2, 4, 8, 16):
            if unittest.is_mpi("impi") and size != 4:
                continue
            if unittest.is_mpi("mpich(>=5.0.0,<5.1.0)") and size != 4:
                continue
            logicals = MPI.Get_abi_fortran_booleans(size)
            if logicals is None:
                continue
            true, false = logicals
            self.assertIsInstance(true, bytes)
            self.assertIsInstance(false, bytes)
            self.assertEqual(len(true), size)
            self.assertEqual(len(false), size)
            self.assertNotEqual(true, false)
            if size not in intcodes:
                continue
            intcode = intcodes[size]
            (true,) = struct.unpack(intcode, true)
            (false,) = struct.unpack(intcode, false)
            self.assertIn(true, {1, -1})
            self.assertIn(false, {0})
        with self.assertRaises(TypeError):
            MPI.Get_abi_fortran_booleans(None)  # type: ignore
        with self.assertRaises(ValueError):
            MPI.Get_abi_fortran_booleans(64)  # size too large
        for badsize in (0, -1):
            if unittest.is_mpi("impi", mpiabi=True):
                continue
            with self.assertRaises(MPI.Exception) as catcher:
                MPI.Get_abi_fortran_booleans(badsize)
            if not unittest.is_mpi("impi"):
                error_class = catcher.exception.Get_error_class()
                self.assertEqual(error_class, MPI.ERR_ARG)

    @unittest.skipMPI("impi", mpiabi=True)
    def testSetFortranInfo(self):
        with self.assertRaises(TypeError):
            MPI.Set_abi_fortran_info(None)  # type: ignore
        info = MPI.Info.Create()
        with self.catchNotImplementedError(5, 0):
            with self.assertRaises(MPI.Exception) as catcher:
                MPI.Set_abi_fortran_info(info)
            if not unittest.is_mpi("impi"):
                error_class = catcher.exception.Get_error_class()
                self.assertEqual(error_class, MPI.ERR_ABI)
        info.Free()

    @unittest.skipMPI("impi", mpiabi=True)
    def testSetFortranBooleans(self):
        with self.assertRaises(TypeError):
            MPI.Set_abi_fortran_booleans(None, b"", b"")  # type: ignore
        with self.assertRaises(TypeError):
            MPI.Set_abi_fortran_booleans(4, None, b"")  # type: ignore
        with self.assertRaises(TypeError):
            MPI.Set_abi_fortran_booleans(4, b"", None)  # type: ignore
        with self.assertRaises(ValueError):
            MPI.Set_abi_fortran_booleans(64, b"", b"")  # size too large
        with self.assertRaises(ValueError):
            MPI.Set_abi_fortran_booleans(4, b"\xff" * 1, b"\x00" * 4)
        with self.assertRaises(ValueError):
            MPI.Set_abi_fortran_booleans(4, b"\xff" * 4, b"\x00" * 1)
        with self.catchNotImplementedError(5, 0):
            for badsize in (0, -1):
                with self.assertRaises(MPI.Exception) as catcher:
                    MPI.Set_abi_fortran_booleans(badsize, b"", b"")
                if not unittest.is_mpi("impi"):
                    error_class = catcher.exception.Get_error_class()
                    self.assertEqual(error_class, MPI.ERR_ARG)
            if MPI.Get_abi_fortran_booleans(4) is not None:
                with self.assertRaises(MPI.Exception) as catcher:
                    MPI.Set_abi_fortran_booleans(4, b"\xff" * 4, b"\x00" * 4)
                if not unittest.is_mpi("impi"):
                    error_class = catcher.exception.Get_error_class()
                    self.assertEqual(error_class, MPI.ERR_ABI)


if __name__ == "__main__":
    unittest.main()
