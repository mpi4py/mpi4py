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
            logicals = MPI.Get_abi_fortran_booleans(size)
            if logicals is None:
                continue
            true, false = logicals
            self.assertIsInstance(true, bytes)
            self.assertIsInstance(false, bytes)
            self.assertNotEqual(true, false)
            if size not in intcodes:
                continue
            intcode = intcodes[size]
            (true,) = struct.unpack(intcode, true)
            (false,) = struct.unpack(intcode, false)
            self.assertIn(true, {1, -1})
            self.assertIn(false, {0})


if __name__ == "__main__":
    unittest.main()
