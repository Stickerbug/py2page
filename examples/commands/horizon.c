/* A dependency-free wallpaper generator. Build with cc -O2 horizon.c -o horizon. */
#include <getopt.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { W = 960, H = 540, LAKE = 388 };
typedef struct { int r, g, b; } Color;
static uint32_t seed = 42;
static Color sky = {35, 56, 117}, horizon = {255, 152, 99};
static const Color sun = {255, 245, 193}, ink = {12, 22, 48};
static int stars, reflection;

static Color mix(Color a, Color b, int t) {
    if (t < 0) t = 0;
    if (t > 256) t = 256;
    return (Color){a.r + (b.r - a.r)*t/256, a.g + (b.g - a.g)*t/256, a.b + (b.b - a.b)*t/256};
}

static int color(const char *s, Color *out) {
    unsigned n;
    if (strlen(s) != 7 || s[0] != '#' || strspn(s+1, "0123456789abcdefABCDEF") != 6) return 0;
    n = (unsigned)strtoul(s+1, NULL, 16);
    *out = (Color){n >> 16, (n >> 8) & 255, n & 255};
    return 1;
}

/* Interpolate ridges at several scales. Integer arithmetic keeps pixels portable. */
static unsigned noise(unsigned x, unsigned y) {
    uint32_t n = x * 1597334677u + y * 3812015801u + seed * 7919u;
    n = (n ^ (n >> 16)) * 2246822519u;
    return (n ^ (n >> 13)) & 65535;
}

static int ridge(int x, int layer) {
    int y = 214 + layer * 27;
    for (int span = 150; span >= 2; span /= 2) {
        int i = x / span, t = x % span, row = layer * 277 + span;
        int a = (int)noise(i, row) - 32768, b = (int)noise(i+1, row) - 32768;
        y += (a * (span-t) + b*t) / 82000;
    }
    return y + (x < 450 ? x - 450 : 0)/7;
}

static Color landscape(int x, int y, const int *edges) {
    int dx = x-652, dy = y-164;
    int d = dx*dx + dy*dy;
    Color c = mix(sky, horizon, y * 256 / 246);
    c = mix(c, sun, d < 65*65 ? 256 : 650000/(d+4100));
    if (stars && y < 132 && noise(x,y) < 52) c = mix(c,sun,150);
    for (int i = 0; i < 7; ++i) {
        if (y < edges[i]) continue;
        c = mix(horizon, sky, 63 + i*21);
        c = mix(c, ink, i*34 + (y - edges[i])/3);
    }
    return c;
}

static void little32(unsigned char *p, uint32_t n) {
    for (int i = 0; i < 4; ++i) p[i] = (unsigned char)(n >> (i*8));
}

static int paint(FILE *out) {
    unsigned char header[54] = {'B','M'}, row[3*W];
    int edges[W][7];
    little32(header+2, 54+3*W*H);
    little32(header+10, 54);
    little32(header+14, 40);
    little32(header+18, W);
    little32(header+22, H);
    header[26] = 1;
    header[28] = 24;
    if (fwrite(header, 1, 54, out) != 54) return 1;
    for (int x = 0; x < W; ++x)
        for (int i = 0; i < 7; ++i)
            edges[x][i] = ridge(x,i);
    for (int y = H-1; y >= 0; --y) {
        for (int x = 0; x < W; ++x) {
            Color c;
            if (reflection && y >= LAKE) {
                int ripple = (int)(noise(x/17,y) % 13) - 6;
                int depth = y - LAKE;
                c = landscape(x, LAKE-depth*2+ripple, edges[x]);
                c = mix(c, ink, 66+depth/3);
                if (abs(x-652) < (int)(noise(1,y) % 94) && noise(x/29,y)%4 == 0)
                    c = mix(c, sun, depth);
            } else {
                c = landscape(x,y,edges[x]);
            }
            row[x*3] = (unsigned char)c.b;
            row[x*3+1] = (unsigned char)c.g;
            row[x*3+2] = (unsigned char)c.r;
        }
        if (fwrite(row, 1, sizeof row, out) != sizeof row) return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    static const struct option opts[] = {
        {"sky", required_argument, NULL, 'a'},
        {"horizon", required_argument, NULL, 'b'},
        {"seed", required_argument, NULL, 'n'},
        {"stars", no_argument, NULL, 's'},
        {"reflection", no_argument, NULL, 'r'},
        {"output", required_argument, NULL, 'o'},
        {"help", no_argument, NULL, 'h'},
        {NULL, 0, NULL, 0}
    };
    const char *path = "landscape.bmp";
    int ch;
    while ((ch = getopt_long(argc, argv, "a:b:n:sro:h", opts, NULL)) != -1) {
        switch (ch) {
        case 'a': if (!color(optarg, &sky)) return 2; break;
        case 'b': if (!color(optarg, &horizon)) return 2; break;
        case 'n':
            if (!*optarg || strlen(optarg)>9 || strspn(optarg,"0123456789")!=strlen(optarg)) {
                fputs("Choose a seed from 0 to 999999999.\n", stderr);
                return 2;
            }
            seed = (uint32_t)strtoul(optarg, NULL, 10);
            break;
        case 's': stars = 1; break;
        case 'r': reflection = 1; break;
        case 'o': path = optarg; break;
        case 'h':
            puts("Usage: horizon [options]\n"
                 "  -a, --sky HEX       Sky color\n"
                 "  -b, --horizon HEX   Horizon color\n"
                 "  -n, --seed INT      Mountain seed\n"
                 "  -s, --stars         Show stars\n"
                 "  -r, --reflection    Reflect the sky in a lake\n"
                 "  -o, --output FILE   Output file\n"
                 "  -h, --help          Show this help");
            return 0;
        default: return 2;
        }
    }
    FILE *out = fopen(path, "wb");
    if (!out) { perror(path); return 1; }
    int failed = paint(out);
    return fclose(out) || failed;
}
