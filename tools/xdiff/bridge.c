/* One fresh WebAssembly instance per operation. No filesystem or system imports. */
#include "git-compat-util.h"
#include "xdiff.h"

#define EXPORT(name) __attribute__((export_name(#name)))
#define MAX_OUTPUT (16u << 20)
static mmbuffer_t output;
static size_t capacity;

EXPORT(allocate) void *allocate(size_t length) { return malloc(length ? length : 1); }
EXPORT(data) char *data(void) { return output.ptr; }
EXPORT(length) size_t length(void) { return output.size; }

static int append(void *unused, mmbuffer_t *chunks, int count) {
    (void)unused;
    for (int i = 0; i < count; ++i) {
        if ((size_t)chunks[i].size > MAX_OUTPUT - output.size) return -1;
        size_t end = output.size + chunks[i].size;
        if (end > capacity) {
            capacity = capacity ? capacity : 4096;
            while (capacity < end) capacity *= 2;
            char *p = realloc(output.ptr, capacity);
            if (!p) return -1;
            output.ptr = p;
        }
        if (chunks[i].size) memcpy(output.ptr + output.size, chunks[i].ptr, chunks[i].size);
        output.size = end;
    }
    return 0;
}

EXPORT(compare) int compare(char *a, int na, char *b, int nb,
                            unsigned flags, int context, int interhunk) {
    mmfile_t before = {a, na}, after = {b, nb};
    xpparam_t params = {.flags = flags};
    xdemitconf_t config = {
        .ctxlen = context, .interhunkctxlen = interhunk, .flags = XDL_EMIT_FUNCNAMES
    };
    xdemitcb_t callback = {.out_line = append};
    return xdl_diff(&before, &after, &params, &config, &callback);
}

EXPORT(merge) int merge(char *a, int na, char *base, int nbase, char *b, int nb,
                        char *ours, char *ancestor, char *theirs,
                        unsigned flags, int style, int favor, int marker) {
    mmfile_t left = {a, na}, original = {base, nbase}, right = {b, nb};
    xmparam_t params = {
        .xpp = {.flags = flags}, .level = XDL_MERGE_ZEALOUS_ALNUM,
        .style = style, .favor = favor, .marker_size = marker,
        .file1 = ours, .ancestor = ancestor, .file2 = theirs
    };
    return xdl_merge(&original, &left, &right, &params, &output);
}
