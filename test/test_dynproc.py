import os

import mpitestutil as testutil
import mpiunittest as unittest

from mpi4py import MPI

try:
    import socket
except ImportError:
    socket = None


def ch4_ucx():
    return (
        "ch4:ucx" in MPI.Get_library_version()
        or os.environ.get("MPICH_CH4_NETMOD") == "ucx"
    )


def ch4_ofi():
    return (
        "ch4:ofi" in MPI.Get_library_version()
        or os.environ.get("MPICH_CH4_NETMOD") == "ofi"
    )


@unittest.skipMPI("mpich(<4.3.0)", not testutil.has_mpi_port())
@unittest.skipMPI("openmpi(<2.0.0)")
@unittest.skipMPI("openmpi(>=5.0.0,<5.0.4)")
@unittest.skipMPI("impi", not testutil.has_mpi_port())
@unittest.skipMPI("msmpi(<8.1.0)")
@unittest.skipMPI("mvapich(<3.0.0)")
class BaseTestMixin(unittest.BaseMixin):
    pass


@unittest.skipIf(MPI.COMM_WORLD.Get_size() < 2, "mpi-world-size<2")
class TestDPM(BaseTestMixin, unittest.TestCase):
    #
    message = [
        None,
        True,
        False,
        -7,
        0,
        7,
        -(2**63) + 1,
        2**63 - 1,
        -2.17,
        0.0,
        +1.62,
        1 + 2j,
        2 - 3j,
        "mpi4py",
        (1, 2, 3),
        [1, 2, 3],
        {1: 2},
    ]

    @unittest.skipMPI("mpich(==3.4.1)", ch4_ofi())
    @unittest.skipMPI("mvapich", ch4_ofi())
    @unittest.skipMPI("impi(<2021.17.0)", MPI.COMM_WORLD.Get_size() > 2)
    def testAcceptConnect(self):
        comm_self = MPI.COMM_SELF
        comm_world = MPI.COMM_WORLD
        wrank = comm_world.Get_rank()
        group_world = comm_world.Get_group()
        group = group_world.Excl([0])
        group_world.Free()
        comm = comm_world.Create(group)
        group.Free()
        if wrank == 0:
            self.assertEqual(comm, MPI.COMM_NULL)
        else:
            self.assertNotEqual(comm, MPI.COMM_NULL)
            self.assertEqual(comm.size, comm_world.size - 1)
            self.assertEqual(comm.rank, comm_world.rank - 1)
        if wrank == 0:
            port = MPI.Open_port()
            comm_world.send(port, dest=1)
            intercomm = comm_self.Accept(port)
            self.assertEqual(intercomm.remote_size, comm_world.size - 1)
            self.assertEqual(intercomm.size, 1)
            self.assertEqual(intercomm.rank, 0)
            MPI.Close_port(port)
        else:
            if wrank == 1:
                port = comm_world.recv(source=0)
            else:
                port = None
            intercomm = comm.Connect(port, root=0)
            self.assertEqual(intercomm.remote_size, 1)
            self.assertEqual(intercomm.size, comm_world.size - 1)
            self.assertEqual(intercomm.rank, comm.rank)
            comm.Free()
        if wrank == 0:
            message = TestDPM.message
            root = MPI.ROOT
        else:
            message = None
            root = 0
        message = intercomm.bcast(message, root)
        if wrank == 0:
            self.assertIsNone(message)
        else:
            self.assertEqual(message, TestDPM.message)
        intercomm.Free()

    def testConnectAccept(self):
        comm_self = MPI.COMM_SELF
        comm_world = MPI.COMM_WORLD
        wrank = comm_world.Get_rank()
        group_world = comm_world.Get_group()
        group = group_world.Excl([0])
        group_world.Free()
        comm = comm_world.Create(group)
        group.Free()
        if wrank == 0:
            self.assertEqual(comm, MPI.COMM_NULL)
        else:
            self.assertNotEqual(comm, MPI.COMM_NULL)
            self.assertEqual(comm.size, comm_world.size - 1)
            self.assertEqual(comm.rank, comm_world.rank - 1)
        if wrank == 0:
            port = comm_world.recv(source=1)
            intercomm = comm_self.Connect(port)
            self.assertEqual(intercomm.remote_size, comm_world.size - 1)
            self.assertEqual(intercomm.size, 1)
            self.assertEqual(intercomm.rank, 0)
        else:
            if wrank == 1:
                port = MPI.Open_port()
                comm_world.send(port, dest=0)
            else:
                port = ""
            intercomm = comm.Accept(port, root=0)
            if wrank == 1:
                MPI.Close_port(port)
            self.assertEqual(intercomm.remote_size, 1)
            self.assertEqual(intercomm.size, comm_world.size - 1)
            self.assertEqual(intercomm.rank, comm.rank)
            comm.Free()
        if wrank == 0:
            message = TestDPM.message
            root = MPI.ROOT
        else:
            message = None
            root = 0
        message = intercomm.bcast(message, root)
        if wrank == 0:
            self.assertIsNone(message)
        else:
            self.assertEqual(message, TestDPM.message)
        intercomm.Free()

    @unittest.skipIf(socket is None, "socket")
    @unittest.skipMPI("impi", testutil.github() and os.name == "nt")
    def testJoin(self):
        assert socket is not None
        rank = MPI.COMM_WORLD.Get_rank()
        server = client = None
        host = socket.gethostname()
        addrinfo = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        addr_families = [info[0] for info in addrinfo]
        # if both INET and INET6 are available, don't assume the order
        # is the same on both server and client. Prefer INET if available.
        addr_family = None
        if socket.AF_INET in addr_families:
            addr_family = socket.AF_INET
        elif socket.AF_INET6 in addr_families:
            addr_family = socket.AF_INET6
        addr_family = MPI.COMM_WORLD.bcast(addr_family, root=0)
        supported = addr_family in addr_families
        supported = MPI.COMM_WORLD.allreduce(supported, op=MPI.LAND)
        if not supported:
            self.skipTest("socket-inet")
        # create server/client sockets
        if rank == 0:  # server
            server = socket.socket(addr_family, socket.SOCK_STREAM)
            server.bind((host, 0))
            server.listen(0)
        if rank == 1:  # client
            client = socket.socket(addr_family, socket.SOCK_STREAM)
        # communicate address
        address = ("0.0.0.0", 0)
        if rank == 0:
            assert server is not None
            address = server.getsockname()
            MPI.COMM_WORLD.ssend(address, 1)
        if rank == 1:
            address = MPI.COMM_WORLD.recv(None, 0)
        MPI.COMM_WORLD.Barrier()
        # stablish client/server connection
        connected = False
        if rank == 0:  # server
            assert server is not None
            client = server.accept()[0]
            server.close()
        if rank == 1:  # client
            assert client is not None
            client.connect(address)
            connected = True
        connected = MPI.COMM_WORLD.bcast(connected, root=1)
        self.assertTrue(connected)
        # test Comm.Join()
        MPI.COMM_WORLD.Barrier()
        if client is not None:
            fd = client.fileno()
            intercomm = MPI.Comm.Join(fd)
            client.close()
            if intercomm != MPI.COMM_NULL:
                self.assertEqual(intercomm.remote_size, 1)
                self.assertEqual(intercomm.size, 1)
                self.assertEqual(intercomm.rank, 0)
                if rank == 0:
                    message = TestDPM.message
                    root = MPI.ROOT
                else:
                    message = None
                    root = 0
                message = intercomm.bcast(message, root)
                if rank == 0:
                    self.assertIsNone(message)
                else:
                    self.assertEqual(message, TestDPM.message)
                intercomm.Free()
        MPI.COMM_WORLD.Barrier()


class TestPort(BaseTestMixin, unittest.TestCase):
    #
    @unittest.skipIf(testutil.singleton(), "singleton")
    def testNamePublishing(self):
        rank = MPI.COMM_WORLD.Get_rank()
        service = f"mpi4py-{rank}"
        port = MPI.Open_port()
        MPI.Publish_name(service, port)
        found = MPI.Lookup_name(service)
        self.assertEqual(port, found)
        MPI.Unpublish_name(service, port)
        MPI.Close_port(port)

    @unittest.skipMPI("msmpi")
    def testPortNameSizeOpen(self):
        # create info to pass hint
        info = MPI.Info.Create()
        # try non-integer value
        for non_integer in ("", "non-integer"):
            if unittest.is_mpi("openmpi(<6.0.0)"):
                if non_integer == "":  # open-mpi/ompi#14246
                    continue
            with self.assertRaises(ValueError):
                info.Set("port_name_size", non_integer)
                MPI.Open_port(info)
        # try a too small value
        if (
            unittest.is_mpi("mpich(>4.3.0)")
            and "HYDI_CONTROL_FD" in os.environ  # Hydra
            and "ch3:" not in MPI.Get_library_version()
        ):
            for smallsize in (0, 1, 2):
                with self.assertRaises(MPI.Exception):
                    info.Set("port_name_size", str(smallsize))
                    MPI.Open_port(info)
        # try out of range values
        for badsize in (-1024, 1 << 64, 1 << 32):
            with self.assertRaises(OverflowError):
                info.Set("port_name_size", str(badsize))
                MPI.Open_port(info)
        # try a large value
        info.Set("port_name_size", str(8192))
        port = MPI.Open_port(info)
        MPI.Close_port(port)
        info.Free()

    @unittest.skipMPI("msmpi")
    @unittest.skipIf(testutil.singleton(), "singleton")
    def testPortNameSizeLookup(self):
        rank = MPI.COMM_WORLD.Get_rank()
        service = f"mpi4py-{rank}"
        port = MPI.Open_port()
        MPI.Publish_name(service, port)
        # create info to pass hint
        info = MPI.Info.Create()
        # try non-integer value
        for non_integer in ("", "non-integer"):
            if unittest.is_mpi("openmpi(<6.0.0)"):
                if non_integer == "":  # open-mpi/ompi#14246
                    continue
            with self.assertRaises(ValueError):
                info.Set("port_name_size", non_integer)
                MPI.Lookup_name(service, info)
        # try a too small value
        if (
            unittest.is_mpi("mpich(>4.3.0)")
            and "HYDI_CONTROL_FD" in os.environ  # Hydra
            and "ch3:" not in MPI.Get_library_version()
        ):
            for smallsize in (0, 1, 2):
                if smallsize == 0:  # pmodels/mpich#8292
                    continue
                with self.assertRaises(MPI.Exception):
                    info.Set("port_name_size", str(smallsize))
                    MPI.Lookup_name(service, info)
        # try out of range values
        for badsize in (-1024, 1 << 64, 1 << 32):
            with self.assertRaises(OverflowError):
                info.Set("port_name_size", str(badsize))
                MPI.Lookup_name(service, info)
        # try a large value
        info.Set("port_name_size", str(8192))
        found = MPI.Lookup_name(service, info)
        self.assertEqual(port, found)
        MPI.Unpublish_name(service, port)
        MPI.Close_port(port)
        info.Free()


if __name__ == "__main__":
    unittest.main()
