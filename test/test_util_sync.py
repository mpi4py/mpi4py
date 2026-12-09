import os
import pathlib
import random
import sys
import time

try:
    import mpiunittest as unittest
except ImportError:
    sys.path.append(os.fspath(pathlib.Path(__file__).resolve().parent))
    import mpiunittest as unittest

try:
    import array
except ImportError:
    array = None

from mpi4py import MPI

if array:
    import mpi4py.util.sync as sync

# ---


def random_sleep(max_sleep=0.01):
    time.sleep(max_sleep * random.random())


# ---


class BaseTest(unittest.BaseMixin):
    pass


# ---


class BaseTestSequential(BaseTest):
    #
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def testWith(self):
        comm = self.COMM
        for _ in range(3):
            counter = sync.Counter(comm=comm)
            with sync.Sequential(comm):
                value = next(counter)
            counter.free()
            self.assertEqual(
                comm.allgather(value),
                list(range(comm.size)),
            )

    def testBeginEnd(self):
        comm = self.COMM
        seq = sync.Sequential(comm)
        for _ in range(3):
            counter = sync.Counter(comm=comm)
            seq.begin()
            value = next(counter)
            seq.end()
            counter.free()
            self.assertEqual(
                comm.allgather(value),
                list(range(comm.size)),
            )


class TestSequentialSelf(BaseTestSequential, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


class TestSequentialWorld(BaseTestSequential, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---


class BaseTestValue(BaseTest):
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def testTypecode(self):
        assert array is not None
        typecodes = tuple(array.typecodes)
        for typecode in typecodes:
            if typecode in "uwe":
                continue
            if typecode in ("Zf", "Zd"):
                try:
                    MPI.Datatype.fromcode(typecode)
                except ValueError:
                    continue
            with self.subTest(typecode=typecode):
                value = sync.Value(typecode)
                self.assertEqual(value.value, 0)
                self.assertEqual(value.typecode, typecode)
                value.free()

    def testTypecodeBad(self):
        for tc in ("c", "u", "w"):
            with self.assertRaises(ValueError):
                sync.Value(tc)
        for tc in (None, int, float, complex):
            with self.assertRaises(TypeError):
                sync.Value(tc)  # ty: ignore[invalid-argument-type]

    def testInitial(self):
        comm = self.COMM
        size = comm.Get_size()
        for root in sorted({0, size // 2, size - 1}):
            value = sync.Value("i", root, comm=comm, root=root)
            self.assertEqual(value.value, root)
            value.free()

    def testInitialBad(self):
        for init in (None, [42], "42", 42.0, 42.0j):
            with self.assertRaises(TypeError):
                sync.Value("i", init)  # ty: ignore[invalid-argument-type]
        for uint in "BHILQ":
            with self.assertRaises(OverflowError):
                sync.Value(uint, -1)

    def testRootBad(self):
        comm = self.COMM
        size = comm.Get_size()
        for root in (-1, size):
            with self.assertRaises(ValueError):
                sync.Value("i", comm=comm, root=root)

    def testValueAttr(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        for root in sorted({0, size // 2, size - 1}):
            value = sync.Value("i", -1, comm=comm, root=root)
            for proc in range(size):
                if rank == proc:
                    value.value = proc
                comm.Barrier()
                self.assertEqual(value.value, proc)
                comm.Barrier()
            value.value = rank
            comm.Barrier()
            self.assertIn(value.value, range(size))
            value.free()

    def testGetSet(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        for root in sorted({0, size // 2, size - 1}):
            value = sync.Value("i", -1, comm=comm, root=root)
            for proc in range(size):
                if rank == proc:
                    previous = value.set(proc)
                    comm.Barrier()
                    self.assertEqual(previous, proc - 1)
                else:
                    comm.Barrier()
                    current = value.get()
                    self.assertEqual(current, proc)
                comm.Barrier()
            value.free()

    def testFree(self):
        comm = self.COMM
        value = sync.Value("i", comm=comm)
        for _ in range(5):
            value.free()
        with self.assertRaises(RuntimeError):
            _ = value.value
        with self.assertRaises(RuntimeError):
            value.value = 0


class TestValueSelf(BaseTestValue, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


class TestValueWorld(BaseTestValue, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---


class BaseTestCounter(BaseTest):
    #
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def testIter(self):
        comm = self.COMM
        size = comm.Get_size()
        counter = sync.Counter(comm=comm)
        for value in counter:
            random_sleep()
            if value >= size - 1:
                break
        counter.free()

    def testNext(self):
        comm = self.COMM
        size = comm.Get_size()
        counter = sync.Counter(comm=comm)
        while True:
            value = next(counter)
            random_sleep()
            if value >= size - 1:
                break
        counter.free()

    def execute(self, counter, its, condition=True):
        values = []
        if condition:
            for _ in range(its):
                value = counter.next()
                values.append(value)
        return sorted(self.COMM.allreduce(values))

    def testDefault(self):
        comm = self.COMM
        size = comm.Get_size()
        counter = sync.Counter(comm=comm)
        values = self.execute(counter, 5)
        counter.free()
        self.assertEqual(values, list(range(5 * size)))

    def testStart(self):
        comm = self.COMM
        size = comm.Get_size()
        counter = sync.Counter(start=7, comm=comm)
        values = self.execute(counter, 5)
        counter.free()
        self.assertEqual(values, list(range(7, 7 + 5 * size)))

    def testStartBad(self):
        comm = self.COMM
        for start in (None, [42], "42", 42.0, 42.0j):
            with self.assertRaises(TypeError):
                sync.Counter(start, typecode="i", comm=comm)  # ty: ignore[invalid-argument-type]
        for uint in "BHILQ":
            with self.assertRaises(OverflowError):
                sync.Counter(-1, typecode=uint, comm=comm)

    def testStep(self):
        comm = self.COMM
        size = comm.Get_size()
        counter = sync.Counter(step=2, comm=comm)
        values = self.execute(counter, 5)
        counter.free()
        self.assertEqual(values, list(range(0, 2 * 5 * size, 2)))

    def testStepBad(self):
        comm = self.COMM
        for step in (None, [1], "1", 1.0, 1.0j):
            with self.assertRaises(TypeError):
                sync.Counter(0, step, typecode="i", comm=comm)  # ty: ignore[invalid-argument-type]
        for uint in "BHILQ":
            with self.assertRaises(OverflowError):
                sync.Counter(0, -1, typecode=uint, comm=comm)

    def testTypecode(self):
        comm = self.COMM
        size = comm.Get_size()
        for typecode in "bBhHiIlLqQ" + "fd":
            counter = sync.Counter(typecode=typecode, comm=comm)
            values = self.execute(counter, 3)
            counter.free()
            self.assertEqual(values, list(range(3 * size)))

    def testTypecodeBad(self):
        comm = self.COMM
        for tc in ("c", "u", "w"):
            with self.assertRaises(ValueError):
                sync.Counter(typecode=tc, comm=comm)
        for tc in (None, int, float, complex):
            with self.assertRaises(TypeError):
                sync.Counter(typecode=tc, comm=comm)  # ty: ignore[invalid-argument-type]

    def testRoot(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        for root in range(size):
            counter = sync.Counter(comm=comm, root=root)
            values = self.execute(counter, 5, rank != root)
            counter.free()
            self.assertEqual(values, list(range(5 * (size - 1))))

    def testRootBad(self):
        comm = self.COMM
        size = comm.Get_size()
        for root in (-1, size):
            with self.assertRaises(ValueError):
                sync.Counter(comm=comm, root=root)

    def testOverflow(self):
        assert array is not None
        comm = self.COMM
        size = comm.Get_size()
        for typecode in "BHILQ":
            typesize = array.array(typecode).itemsize
            maxvalue = (1 << 8 * typesize) - 1
            counter = sync.Counter(maxvalue, typecode=typecode, comm=comm)
            counter.next()
            comm.Barrier()
            value = counter.next(0)
            self.assertEqual(value, size - 1)
            counter.free()

    def testInt(self):
        comm = self.COMM
        for typecode in "bBhHiIlLqQ":
            counter = sync.Counter(typecode=typecode, comm=comm)
            value = counter.next()
            counter.free()
            allvalues = sorted(comm.allgather(value))
            for index, value in enumerate(allvalues):
                self.assertIsInstance(value, int)
                self.assertEqual(value, index)

    def testFloat(self):
        comm = self.COMM
        for typecode in ("f", "d"):
            counter = sync.Counter(typecode=typecode, comm=comm)
            value = counter.next()
            counter.free()
            allvalues = sorted(comm.allgather(value))
            for index, value in enumerate(allvalues):
                self.assertIsInstance(value, float)
                self.assertEqual(value, index)

    @unittest.skipIf(sys.version_info < (3, 15), "py315")
    def testComplex(self):
        comm = self.COMM
        for typecode in ("Zf", "Zd", "F", "D"):
            counter = sync.Counter(step=1j, typecode=typecode, comm=comm)
            value = counter.next()
            counter.free()
            allvalues = sorted(comm.allgather(value), key=lambda z: z.imag)
            for index, value in enumerate(allvalues):
                self.assertIsInstance(value, complex)
                self.assertEqual(value, index * 1j)

    def testFree(self):
        comm = self.COMM
        counter = sync.Counter(comm=comm)
        for _ in range(5):
            counter.free()
        self.assertRaises(RuntimeError, counter.next)


class TestCounterSelf(BaseTestCounter, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


class TestCounterWorld(BaseTestCounter, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---


class BaseTestMutexBasic(BaseTest):
    #
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def setUp(self):
        self.mutex = sync.Mutex(comm=self.COMM)

    def tearDown(self):
        self.mutex.free()

    def testExclusion(self):
        comm = self.COMM
        mutex = self.mutex
        counter = sync.Counter(comm=comm)
        values = []
        comm.Barrier()
        mutex.acquire()
        for _ in range(10):
            values.append(next(counter))
        mutex.release()
        counter.free()
        first, last = values[0], values[-1]
        self.assertEqual(first % 10, 0)
        self.assertEqual(last - first + 1, 10)
        self.assertEqual(values, list(range(first, last + 1)))

    def testFairness(self):
        comm = self.COMM
        mutex = self.mutex
        number = 0
        counter = sync.Counter(comm=comm)
        while next(counter) < comm.Get_size() * 5:
            mutex.acquire()
            number += 1
            mutex.release()
            comm.Barrier()
        counter.free()
        self.assertEqual(number, 5)

    def testWith(self):
        def test_with():
            mutex = self.mutex
            self.assertFalse(mutex.owned())
            self.assertRaises(RuntimeError, mutex.release)
            with mutex:
                self.assertTrue(mutex.owned())
                self.assertRaises(RuntimeError, mutex.acquire)
            self.assertFalse(mutex.owned())
            self.assertRaises(RuntimeError, mutex.release)

        for _ in range(5):
            self.COMM.Barrier()
            test_with()
        for _ in range(5):
            random_sleep()
            test_with()

    def testAcquireRelease(self):
        def test_acquire_release():
            mutex = self.mutex
            self.assertFalse(mutex.owned())
            self.assertRaises(RuntimeError, mutex.release)
            locked = mutex.acquire()
            self.assertTrue(locked)
            self.assertTrue(mutex.owned())
            self.assertRaises(RuntimeError, mutex.acquire)
            mutex.release()
            self.assertFalse(mutex.owned())
            self.assertRaises(RuntimeError, mutex.release)

        for _ in range(5):
            self.COMM.Barrier()
            test_acquire_release()
        for _ in range(5):
            random_sleep()
            test_acquire_release()

    def testAcquireNonblocking(self):
        def test_acquire_nonblocking():
            comm = self.COMM
            mutex = self.mutex
            self.assertFalse(mutex.owned())
            comm.Barrier()
            locked = mutex.acquire(blocking=False)
            comm.Barrier()
            self.assertEqual(mutex.owned(), locked)
            if locked:
                mutex.release()
            self.assertFalse(mutex.owned())
            states = comm.allgather(locked)
            self.assertEqual(states.count(True), 1)
            comm.Barrier()
            while not mutex.acquire(blocking=False):
                pass
            mutex.release()
            comm.Barrier()

        for _ in range(5):
            self.COMM.Barrier()
            test_acquire_nonblocking()
        for _ in range(5):
            random_sleep()
            test_acquire_nonblocking()

    def testAcquireFree(self):
        mutex = self.mutex
        mutex.acquire()
        for _ in range(5):
            mutex.free()
        self.assertRaises(RuntimeError, mutex.acquire)
        self.assertRaises(RuntimeError, mutex.acquire, True)
        self.assertRaises(RuntimeError, mutex.acquire, False)
        self.assertRaises(RuntimeError, mutex.release)
        self.assertRaises(RuntimeError, mutex.owned)
        self.assertRaises(RuntimeError, mutex.locked)

    def testLocked(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        mutex = self.mutex
        self.assertFalse(mutex.owned())
        self.assertFalse(mutex.locked())
        for owner in range(size):
            comm.Barrier()
            if rank == owner:
                mutex.acquire()
            comm.Barrier()
            self.assertEqual(mutex.owned(), rank == owner)
            self.assertTrue(mutex.locked())
            comm.Barrier()
            if rank == owner:
                mutex.release()
            comm.Barrier()
            self.assertFalse(mutex.owned())
            self.assertFalse(mutex.locked())
        comm.Barrier()
        mutex.acquire()
        self.assertTrue(mutex.owned())
        self.assertTrue(mutex.locked())
        mutex.release()
        comm.Barrier()
        self.assertFalse(mutex.owned())
        self.assertFalse(mutex.locked())

    def testFree(self):
        mutex = self.mutex
        for _ in range(5):
            mutex.free()
        self.assertRaises(RuntimeError, mutex.acquire)
        self.assertRaises(RuntimeError, mutex.acquire, True)
        self.assertRaises(RuntimeError, mutex.acquire, False)
        self.assertRaises(RuntimeError, mutex.release)
        self.assertRaises(RuntimeError, mutex.owned)
        self.assertRaises(RuntimeError, mutex.locked)


class TestMutexBasicSelf(BaseTestMutexBasic, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


@unittest.skipMPI("msmpi")
class TestMutexBasicWorld(BaseTestMutexBasic, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD

    @unittest.skipMPI("msmpi")
    def testExclusion(self):
        super().testExclusion()


# ---


class BaseTestMutexRecursive(BaseTest):
    #
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def setUp(self):
        self.mutex = sync.Mutex(recursive=True, comm=self.COMM)

    def tearDown(self):
        self.mutex.free()

    def testWith(self):
        def test_with():
            mutex = self.mutex
            self.assertEqual(mutex.count(), 0)
            self.assertRaises(RuntimeError, mutex.release)
            with mutex:
                self.assertEqual(mutex.count(), 1)
                with mutex:
                    self.assertEqual(mutex.count(), 2)
                    with mutex:
                        self.assertEqual(mutex.count(), 3)
                    self.assertEqual(mutex.count(), 2)
                self.assertEqual(mutex.count(), 1)
            self.assertEqual(mutex.count(), 0)
            self.assertRaises(RuntimeError, mutex.release)

        for _ in range(5):
            self.COMM.Barrier()
            test_with()
        for _ in range(5):
            random_sleep()
            test_with()

    def testAcquireRelease(self):
        def test_acquire_release():
            mutex = self.mutex
            self.assertFalse(mutex.owned())
            self.assertEqual(mutex.count(), 0)
            self.assertRaises(RuntimeError, mutex.release)
            mutex.acquire()
            self.assertTrue(mutex.owned())
            self.assertEqual(mutex.count(), 1)
            mutex.acquire()
            self.assertTrue(mutex.owned())
            self.assertEqual(mutex.count(), 2)
            mutex.acquire()
            self.assertTrue(mutex.owned())
            self.assertEqual(mutex.count(), 3)
            mutex.release()
            self.assertTrue(mutex.owned())
            self.assertEqual(mutex.count(), 2)
            mutex.release()
            self.assertTrue(mutex.owned())
            self.assertEqual(mutex.count(), 1)
            mutex.release()
            self.assertFalse(mutex.owned())
            self.assertEqual(mutex.count(), 0)
            self.assertRaises(RuntimeError, mutex.release)

        for _ in range(5):
            self.COMM.Barrier()
            test_acquire_release()
        for _ in range(5):
            random_sleep()
            test_acquire_release()

    def testAcquireNonblocking(self):
        def test_acquire_nonblocking():
            comm = self.COMM
            mutex = self.mutex
            self.assertEqual(mutex.count(), 0)
            comm.Barrier()
            locked = mutex.acquire(blocking=False)
            self.assertEqual(mutex.owned(), locked)
            comm.Barrier()
            self.assertEqual(mutex.count(), int(locked))
            if locked:
                self.assertEqual(mutex.count(), 1)
                flag = mutex.acquire(blocking=False)
                self.assertTrue(flag)
                self.assertEqual(mutex.count(), 2)
                flag = mutex.acquire(blocking=True)
                self.assertTrue(flag)
                self.assertEqual(mutex.count(), 3)
                mutex.release()
                self.assertEqual(mutex.count(), 2)
                mutex.release()
                self.assertEqual(mutex.count(), 1)
                mutex.release()
            comm.Barrier()
            self.assertFalse(mutex.owned())
            self.assertEqual(mutex.count(), 0)
            states = comm.allgather(locked)
            self.assertEqual(states.count(True), 1)
            comm.Barrier()
            while not mutex.acquire(blocking=False):
                pass
            mutex.release()
            comm.Barrier()

        for _ in range(5):
            self.COMM.Barrier()
            test_acquire_nonblocking()
        for _ in range(5):
            random_sleep()
            test_acquire_nonblocking()

    def testAcquireFree(self):
        mutex = self.mutex
        mutex.acquire()
        mutex.acquire()
        mutex.acquire()
        for _ in range(5):
            mutex.free()
        self.assertRaises(RuntimeError, mutex.acquire)
        self.assertRaises(RuntimeError, mutex.acquire, True)
        self.assertRaises(RuntimeError, mutex.acquire, False)
        self.assertRaises(RuntimeError, mutex.release)
        self.assertRaises(RuntimeError, mutex.owned)
        self.assertRaises(RuntimeError, mutex.locked)
        self.assertRaises(RuntimeError, mutex.count)

    def testLocked(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        mutex = self.mutex
        self.assertFalse(mutex.owned())
        self.assertFalse(mutex.locked())
        for owner in range(size):
            comm.Barrier()
            if rank == owner:
                mutex.acquire()
            comm.Barrier()
            self.assertEqual(mutex.owned(), rank == owner)
            self.assertTrue(mutex.locked())
            comm.Barrier()
            if rank == owner:
                mutex.acquire()
            comm.Barrier()
            self.assertEqual(mutex.owned(), rank == owner)
            self.assertTrue(mutex.locked())
            comm.Barrier()
            if rank == owner:
                mutex.release()
            comm.Barrier()
            self.assertEqual(mutex.owned(), rank == owner)
            self.assertTrue(mutex.locked())
            comm.Barrier()
            if rank == owner:
                mutex.release()
            comm.Barrier()
            self.assertFalse(mutex.owned())
            self.assertFalse(mutex.locked())
        comm.Barrier()
        mutex.acquire()
        self.assertTrue(mutex.owned())
        self.assertTrue(mutex.locked())
        mutex.release()
        comm.Barrier()
        self.assertFalse(mutex.owned())
        self.assertFalse(mutex.locked())

    def testFree(self):
        mutex = self.mutex
        for _ in range(5):
            mutex.free()
        self.assertRaises(RuntimeError, mutex.acquire)
        self.assertRaises(RuntimeError, mutex.acquire, True)
        self.assertRaises(RuntimeError, mutex.acquire, False)
        self.assertRaises(RuntimeError, mutex.release)
        self.assertRaises(RuntimeError, mutex.owned)
        self.assertRaises(RuntimeError, mutex.locked)
        self.assertRaises(RuntimeError, mutex.count)


class TestMutexRecursiveSelf(BaseTestMutexRecursive, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


@unittest.skipMPI("msmpi")
class TestMutexRecursiveWorld(BaseTestMutexRecursive, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---


class BaseTestCondition(BaseTest):
    #
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def setUp(self):
        self.condition = sync.Condition(comm=self.COMM)

    def tearDown(self):
        self.condition.free()

    def testWaitNotify(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        cv = self.condition
        if rank == 0:
            with cv:
                num = cv.notify()
            self.assertEqual(num, 0)
            comm.Barrier()
            while num < size - 1:
                with cv:
                    num += cv.notify()
                    random_sleep()
            with cv:
                num = cv.notify()
            self.assertEqual(num, 0)
        else:
            comm.Barrier()
            with cv:
                random_sleep()
                cv.wait()
        with cv:
            num = cv.notify(n=-42)
            self.assertEqual(num, 0)
            num = cv.notify(n=0)
            self.assertEqual(num, 0)
        self.assertRaises(RuntimeError, cv.wait)
        self.assertRaises(RuntimeError, cv.notify)

    def testWaitForNotify(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        cv = self.condition
        if rank == 0:
            with cv:
                num = cv.notify()
            self.assertEqual(num, 0)
            comm.Barrier()
            reqs1 = [comm.isend(00, dest) for dest in range(1, size)]
            reqs2 = [comm.isend(42, dest) for dest in range(1, size)]
            while num < size - 1:
                MPI.Request.Testall(reqs1)
                with cv:
                    num += cv.notify()
                    random_sleep()
            self.assertEqual(num, size - 1)
            MPI.Request.Waitall(reqs2)
            with cv:
                num = cv.notify()
            self.assertEqual(num, 0)
        else:
            comm.Barrier()
            with cv:
                random_sleep()
                result = cv.wait_for(lambda: comm.recv())
            self.assertEqual(result, 42)
        result = cv.wait_for(lambda: 42)
        self.assertEqual(result, 42)
        self.assertRaises(RuntimeError, cv.wait_for, lambda: False)
        self.assertRaises(RuntimeError, cv.notify)

    def testWaitNotifyAll(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        cv = self.condition
        if rank == 0:
            with cv:
                num = cv.notify_all()
            self.assertEqual(num, 0)
            comm.Barrier()
            while num < size - 2:
                with cv:
                    num += cv.notify_all()
                    random_sleep()
            self.assertEqual(num, max(0, size - 2))
            with cv:
                num = cv.notify()
            self.assertEqual(num, 0)
        elif rank == 1:
            comm.Barrier()
        else:
            comm.Barrier()
            with cv:
                random_sleep()
                cv.wait()
        self.assertRaises(RuntimeError, cv.wait)
        self.assertRaises(RuntimeError, cv.notify_all)

    def testAcquireFree(self):
        cv = self.condition
        cv.acquire()
        for _ in range(5):
            cv.free()

    def testLocked(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        cv = self.condition
        self.assertFalse(cv.owned())
        self.assertFalse(cv.locked())
        for owner in range(size):
            comm.Barrier()
            if rank == owner:
                cv.acquire()
            comm.Barrier()
            self.assertEqual(cv.owned(), rank == owner)
            self.assertTrue(cv.locked())
            comm.Barrier()
            if rank == owner:
                cv.release()
            comm.Barrier()
            self.assertFalse(cv.owned())
            self.assertFalse(cv.locked())
        comm.Barrier()
        cv.acquire()
        self.assertTrue(cv.owned())
        self.assertTrue(cv.locked())
        cv.release()
        comm.Barrier()
        self.assertFalse(cv.owned())
        self.assertFalse(cv.locked())

    def testFree(self):
        cv = self.condition
        for _ in range(5):
            cv.free()
        self.assertRaises(RuntimeError, cv.acquire)
        self.assertRaises(RuntimeError, cv.acquire, True)
        self.assertRaises(RuntimeError, cv.acquire, False)
        self.assertRaises(RuntimeError, cv.release)
        self.assertRaises(RuntimeError, cv.owned)
        self.assertRaises(RuntimeError, cv.locked)
        self.assertRaises(RuntimeError, cv.wait)
        self.assertRaises(RuntimeError, cv.wait_for, lambda: True)
        self.assertRaises(RuntimeError, cv.wait_for, lambda: False)
        self.assertRaises(RuntimeError, cv.notify)
        self.assertRaises(RuntimeError, cv.notify_all)


class TestConditionSelf(BaseTestCondition, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


@unittest.skipMPI("msmpi")
class TestConditionWorld(BaseTestCondition, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---


class BaseTestConditionMutex(BaseTestCondition):
    #
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def setUp(self):
        comm = self.COMM
        self.mutex = sync.Mutex(comm=comm)
        self.condition = sync.Condition(self.mutex)

    def tearDown(self):
        self.mutex.free()
        self.condition.free()

    def testInitWithBadMutexType(self):
        with self.assertRaises(TypeError):
            sync.Condition("mutex")  # ty: ignore

    def testInitWithFreedMutex(self):
        self.mutex.free()
        with self.assertRaises(RuntimeError):
            sync.Condition(self.mutex)

    def testUseMutexAfterFree(self):
        self.condition.acquire()
        self.assertTrue(self.mutex.owned())
        self.condition.free()
        self.assertFalse(self.mutex.owned())
        self.mutex.acquire()
        self.assertTrue(self.mutex.owned())
        self.mutex.release()
        self.assertFalse(self.mutex.owned())


class TestConditionMutexSelf(BaseTestConditionMutex, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


@unittest.skipMPI("msmpi")
class TestConditionMutexWorld(BaseTestConditionMutex, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---


class BaseTestSemaphore(BaseTest):
    #
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def setUp(self):
        comm = self.COMM
        value = max(1, comm.Get_size() - 1)
        self.semaphore = sync.Semaphore(value, bounded=False, comm=comm)

    def tearDown(self):
        self.semaphore.free()

    def testValue(self):
        sem = self.semaphore
        self.assertRaises(ValueError, sem.release, 0)
        self.assertRaises(ValueError, sem.release, -1)
        self.assertRaises(ValueError, sync.Semaphore, -1)

    def testTypecode(self):
        assert array is not None
        typesize = array.array("i").itemsize
        maxvalue = (1 << 8 * typesize - 1) - 1
        for value in (maxvalue - 1, maxvalue, maxvalue + 1):
            sem = sync.Semaphore(value)
            typecode = sem._counter._typecode  # ty: ignore
            expected = "i" if value <= maxvalue else "q"
            self.assertEqual(typecode, expected)
            sem.free()

    def testBounded(self):
        sem = self.semaphore
        comm = self.COMM
        count = max(1, comm.size - 1)
        counter = sem._counter  # ty: ignore
        sem._bounded = False  # ty: ignore
        if comm.size > 1:
            if comm.rank == 0:
                sem.release()
        comm.Barrier()
        self.assertEqual(counter.next(0), comm.size)
        comm.Barrier()
        if comm.size > 1:
            if comm.rank == 0:
                sem.acquire()
        comm.Barrier()
        self.assertEqual(counter.next(0), count)
        sem._bounded = True  # ty: ignore
        self.assertRaises(ValueError, sem.release)
        comm.Barrier()
        sem.acquire()
        sem.release()
        comm.Barrier()
        self.assertEqual(counter.next(0), count)

    def testOverflow(self):
        assert array is not None
        sem = self.semaphore
        typesize = array.array("i").itemsize
        maxvalue = (1 << 8 * typesize) - 1
        with self.assertRaises(OverflowError):
            sem.release(maxvalue)

    def testWith(self):
        def test_with():
            sem = self.semaphore
            with sem:
                pass

        for _ in range(5):
            self.COMM.Barrier()
            test_with()
        for _ in range(5):
            random_sleep()
            test_with()

    def testAcquireRelease(self):
        def test_acquire_release():
            sem = self.semaphore
            locked = sem.acquire()
            sem.release()
            self.assertTrue(locked)

        for _ in range(5):
            self.COMM.Barrier()
            test_acquire_release()
        for _ in range(5):
            random_sleep()
            test_acquire_release()

    def testAcquireNonblocking(self):
        def test_acquire_nonblocking():
            sem = self.semaphore
            comm = self.COMM
            count = max(1, comm.size - 1)
            counter = sem._counter  # ty: ignore
            comm.Barrier()
            locked = sem.acquire(blocking=False)
            comm.Barrier()
            self.assertEqual(counter.next(0), 0)
            comm.Barrier()
            if locked:
                sem.release()
            comm.Barrier()
            states = comm.allgather(locked)
            self.assertEqual(states.count(True), count)
            self.assertEqual(counter.next(0), count)
            comm.Barrier()
            while not sem.acquire(blocking=False):
                random_sleep()
            sem.release()
            comm.Barrier()
            self.assertEqual(counter.next(0), count)

        for _ in range(5):
            self.COMM.Barrier()
            test_acquire_nonblocking()
        for _ in range(5):
            random_sleep()
            test_acquire_nonblocking()

    def testAcquireFree(self):
        comm = self.COMM
        sem = self.semaphore
        if comm.rank > 0:
            sem.acquire()
        for _ in range(5):
            sem.free()

    def testFree(self):
        sem = self.semaphore
        for _ in range(5):
            sem.free()
        self.assertRaises(RuntimeError, sem.acquire)
        self.assertRaises(RuntimeError, sem.release)


class TestSemaphoreSelf(BaseTestSemaphore, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


@unittest.skipMPI("msmpi")
class TestSemaphoreWorld(BaseTestSemaphore, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---


class BaseTestEvent(BaseTest):
    COMM = MPI.Intracomm(MPI.COMM_NULL)

    def testSetWaitClear(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        for root in sorted({0, size // 2, size - 1}):
            event = sync.Event(comm=comm, root=root)
            for proc in sorted({0, size // 2, size - 1}):
                self.assertFalse(event.is_set())
                comm.Barrier()
                if rank == proc:
                    event.set()
                event.wait()
                self.assertTrue(event.is_set())
                comm.Barrier()
                if rank == proc:
                    event.clear()
                comm.Barrier()
            event.free()

    def testWaitAfterSet(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        for root in sorted({0, size // 2, size - 1}):
            event = sync.Event(comm=comm, root=root)
            for proc in sorted({0, size // 2, size - 1}):
                self.assertFalse(event.is_set())
                comm.Barrier()
                if rank == proc:
                    event.set()
                comm.Barrier()
                self.assertTrue(event.is_set())
                event.wait()
                self.assertTrue(event.is_set())
                event.wait()
                self.assertTrue(event.is_set())
                comm.Barrier()
                if rank == proc:
                    event.clear()
                comm.Barrier()
                self.assertFalse(event.is_set())
            event.free()

    def testWaitBeforeSet(self):
        comm = self.COMM
        size = comm.Get_size()
        rank = comm.Get_rank()
        for root in sorted({0, size - 1}):
            event = sync.Event(comm=comm, root=root)
            for proc in sorted({0, size - 1}):
                self.assertFalse(event.is_set())
                comm.Barrier()
                if rank == proc:
                    time.sleep(1 / 16)
                    event.set()
                else:
                    event.wait()
                self.assertTrue(event.is_set())
                event.wait()
                self.assertTrue(event.is_set())
                comm.Barrier()
                if rank == proc:
                    event.clear()
                comm.Barrier()
                self.assertFalse(event.is_set())
            event.free()


class TestEventSelf(BaseTestEvent, unittest.TestCase):
    #
    COMM = MPI.COMM_SELF


@unittest.skipMPI("msmpi")
class TestEventWorld(BaseTestEvent, unittest.TestCase):
    #
    COMM = MPI.COMM_WORLD


# ---

if array is None:
    unittest.skip("array")(BaseTest)

try:
    MPI.Win.Allocate(1, 1, MPI.INFO_NULL, MPI.COMM_SELF).Free()
except (NotImplementedError, MPI.Exception):
    unittest.skip("mpi-win-allocate")(BaseTest)

# ---

if __name__ == "__main__":
    unittest.main()
