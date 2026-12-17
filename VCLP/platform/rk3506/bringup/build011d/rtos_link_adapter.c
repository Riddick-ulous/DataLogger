/* Core1 SDK RT-Thread allocator integration and explicit unavailable-I/O policy.
 * Newlib _malloc_r/_free_r/_calloc_r/_realloc_r already use RT-Thread's
 * core-private heap; do not install a second break allocator. The retained
 * probe is not called during startup. No application-private heap guarantee. */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <reent.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <rtthread.h>

static int vclp_cpp_started;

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
 * reviewed dedicated thread must own all VCLP C++ calls, with sufficient
 * stack and qualified TLS/exception support. Never retry after an exception
 * or abandoned owner. This guard is not an allocator isolation mechanism. */
int vclp_011d_link_probe(void)
{
    rt_base_t level = rt_hw_interrupt_disable();
    rt_thread_t caller = rt_thread_self();
    if (!caller || rt_interrupt_get_nest() || vclp_cpp_started) {
        rt_hw_interrupt_enable(level);
        return -1;
    }
    vclp_cpp_started = 1;
    rt_hw_interrupt_enable(level);
    return vclp_011d_static_selfcheck();
}
