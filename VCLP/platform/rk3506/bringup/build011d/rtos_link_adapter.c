/* Core1 private C++ heap and explicit unavailable-I/O policy for 011D-02B.
 * Included only in the Core1 SDK application translation unit. Not yet
 * invoked by firmware startup. No global or cross-core heap sharing. */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <reent.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <rtthread.h>

#define VCLP_CPP_HEAP_BYTES (64U * 1024U)
static uint8_t vclp_cpp_heap[VCLP_CPP_HEAP_BYTES] __attribute__((aligned(16)));
static size_t vclp_cpp_break;
static rt_thread_t vclp_cpp_owner;
static int vclp_cpp_started;

static int vclp_cpp_is_owner(void)
{
    return vclp_cpp_owner && !rt_interrupt_get_nest() &&
           rt_thread_self() == vclp_cpp_owner;
}

/* GNU ld --wrap redirects external calls to the existing SDK reentrant
 * interfaces without overriding definitions in its syscalls object.
 * newlib malloc owns the contents; only this adapter owns its break.
 * Return the old break, including for a zero increment. Never hand out
 * memory from the RT-Thread heap or another AMP core. */
void *__wrap__sbrk_r(struct _reent *r, ptrdiff_t increment)
{
    size_t next;
    if (!vclp_cpp_is_owner()) {
        r->_errno = EPERM;
        return (void *)-1;
    }
    if (increment >= 0) {
        if ((size_t)increment > sizeof(vclp_cpp_heap) - vclp_cpp_break) {
            r->_errno = ENOMEM;
            return (void *)-1;
        }
        next = vclp_cpp_break + (size_t)increment;
    } else {
        /* Also handles PTRDIFF_MIN without signed overflow. */
        size_t decrease = (size_t)(-(increment + 1)) + 1U;
        if (decrease > vclp_cpp_break) {
            r->_errno = ENOMEM;
            return (void *)-1;
        }
        next = vclp_cpp_break - decrease;
    }
    void *old = vclp_cpp_heap + vclp_cpp_break;
    vclp_cpp_break = next;
    return old;
}

/* This user core has no POSIX file service, console or descriptors. These
 * are explicit reentrant failure paths, never fake successful I/O. */
int __wrap__close_r(struct _reent *r, int fd)
{ (void)fd; r->_errno = EBADF; return -1; }
int __wrap__fstat_r(struct _reent *r, int fd, struct stat *st)
{ (void)fd; (void)st; r->_errno = EBADF; return -1; }
int __wrap__isatty_r(struct _reent *r, int fd)
{ (void)fd; r->_errno = EBADF; return 0; }
_off_t __wrap__lseek_r(struct _reent *r, int fd, _off_t off, int whence)
{ (void)fd; (void)off; (void)whence; r->_errno = EBADF; return (_off_t)-1; }
_ssize_t __wrap__read_r(struct _reent *r, int fd, void *buf, size_t count)
{ (void)fd; (void)buf; (void)count; r->_errno = EBADF; return (_ssize_t)-1; }
_ssize_t __wrap__write_r(struct _reent *r, int fd, const void *buf, size_t count)
{ (void)fd; (void)buf; (void)count; r->_errno = EBADF; return (_ssize_t)-1; }

extern int vclp_011d_static_selfcheck(void);

/* Retained by final link, deliberately not called by 02B startup. A later
 * reviewed dedicated thread must own all C++/newlib calls, with sufficient
 * stack and qualified TLS/exception support. Never retry after an exception
 * or abandoned owner. This is not a general allocator isolation mechanism. */
int vclp_011d_link_probe(void)
{
    rt_base_t level = rt_hw_interrupt_disable();
    rt_thread_t caller = rt_thread_self();
    if (!caller || rt_interrupt_get_nest() || vclp_cpp_started) {
        rt_hw_interrupt_enable(level);
        return -1;
    }
    vclp_cpp_owner = caller;
    vclp_cpp_started = 1;
    rt_hw_interrupt_enable(level);
    return vclp_011d_static_selfcheck();
}
