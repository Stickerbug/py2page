/* Minimal host definitions for the unmodified xdiff sources. */
#pragma once
#include <ctype.h>
#include <stddef.h>
#include <stdbool.h>
#include <limits.h>
#include <regex.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define xmalloc malloc
#define xcalloc calloc
#define xrealloc realloc
#define BUG(...) __builtin_trap()
/* No caller can supply ignore_regex. Fail closed on accidental future use. */
#define regexec_buf(...) (__builtin_trap(), 1)
#define UNUSED __attribute__((unused))

static inline int signed_add_overflows(long a, long b) {
    long out;
    return __builtin_add_overflow(a, b, &out);
}
static inline size_t st_add(size_t a, size_t b) {
    size_t out;
    if (__builtin_add_overflow(a, b, &out)) __builtin_trap();
    return out;
}
#define st_add4(a,b,c,d) st_add(st_add(a,b),st_add(c,d))
#define st_add5(a,b,c,d,e) st_add(st_add4(a,b,c,d),e)
