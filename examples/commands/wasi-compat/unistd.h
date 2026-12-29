/* Optional, explicit include path for commands with best-effort metadata copying.
 * WASI Preview 1 has no file ownership. Never report a successful owner change.
 */
#pragma once
#include_next <unistd.h>
#ifdef __wasi__
#include <errno.h>
static inline int chown(const char *path, uid_t uid, gid_t gid) {
    (void)path;
    (void)uid;
    (void)gid;
    errno = ENOTSUP;
    return -1;
}
#endif
