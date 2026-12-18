cdef extern from "Python.h":
    object PyLong_FromString(const char *str, char**, int)


cdef inline Py_ssize_t port_name_size(MPI_Info info) except -1:
    if info == MPI_INFO_NULL: return MPI_MAX_PORT_NAME
    cdef char *key = b"port_name_size", value[MPI_MAX_INFO_VAL+1]
    cdef int buflen = <int>sizeof(value), flag = 0
    CHKERR( MPI_Info_get_string(info, key, &buflen, value, &flag) )
    if flag == 0: return MPI_MAX_PORT_NAME
    cdef Py_ssize_t size = PyLong_FromString(value, NULL, 10)
    if size < 0:
        raise OverflowError(f"info hint 'port_name_size' is negative: {size}")
    if size > INT_MAX:  # most likely a user bug, 2 GiB should be plenty!
        raise OverflowError(f"info hint 'port_name_size' is too large: {size}")
    return size if size >= MPI_MAX_PORT_NAME else MPI_MAX_PORT_NAME


cdef inline _PyMem allocate_port_name(MPI_Info info, char **portname):
    cdef Py_ssize_t size = port_name_size(info)
    cdef _PyMem mem = allocate(size+1, sizeof(char), portname)
    if portname != NULL: portname[0][0] = portname[0][size] = 0
    return mem
