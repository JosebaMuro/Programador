/* Implementa los __isoc23_* que glibc 2.38 introdujo (C23: strtol acepta "0b…") sobre las funciones
   clásicas, para que los binarios no exijan glibc 2.38. Ocultos: cada biblioteca usa su copia. */
#undef _GNU_SOURCE
#define _ISOC99_SOURCE 1
#include <inttypes.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>
#define H __attribute__((visibility("hidden")))
H long __isoc23_strtol(const char *n, char **e, int b) { return strtol(n, e, b); }
H long long __isoc23_strtoll(const char *n, char **e, int b) { return strtoll(n, e, b); }
H unsigned long __isoc23_strtoul(const char *n, char **e, int b) { return strtoul(n, e, b); }
H unsigned long long __isoc23_strtoull(const char *n, char **e, int b) { return strtoull(n, e, b); }
H intmax_t __isoc23_strtoimax(const char *n, char **e, int b) { return strtoimax(n, e, b); }
H uintmax_t __isoc23_strtoumax(const char *n, char **e, int b) { return strtoumax(n, e, b); }
H long __isoc23_wcstol(const wchar_t *n, wchar_t **e, int b) { return wcstol(n, e, b); }
H long long __isoc23_wcstoll(const wchar_t *n, wchar_t **e, int b) { return wcstoll(n, e, b); }
H unsigned long __isoc23_wcstoul(const wchar_t *n, wchar_t **e, int b) { return wcstoul(n, e, b); }
H unsigned long long __isoc23_wcstoull(const wchar_t *n, wchar_t **e, int b) { return wcstoull(n, e, b); }
H int __isoc23_vsscanf(const char *s, const char *f, va_list a) { return vsscanf(s, f, a); }
H int __isoc23_vfscanf(FILE *s, const char *f, va_list a) { return vfscanf(s, f, a); }
H int __isoc23_vscanf(const char *f, va_list a) { return vscanf(f, a); }
H int __isoc23_sscanf(const char *s, const char *f, ...) { va_list a; va_start(a, f); int r = vsscanf(s, f, a); va_end(a); return r; }
H int __isoc23_fscanf(FILE *s, const char *f, ...) { va_list a; va_start(a, f); int r = vfscanf(s, f, a); va_end(a); return r; }
H int __isoc23_scanf(const char *f, ...) { va_list a; va_start(a, f); int r = vscanf(f, a); va_end(a); return r; }
H int __isoc23_vswscanf(const wchar_t *s, const wchar_t *f, va_list a) { return vswscanf(s, f, a); }
H int __isoc23_swscanf(const wchar_t *s, const wchar_t *f, ...) { va_list a; va_start(a, f); int r = vswscanf(s, f, a); va_end(a); return r; }

/* arc4random (glibc 2.36) lo usa std::random_device de la libstdc++ estática */
#include <sys/random.h>
#include <stdint.h>
H uint32_t arc4random(void) { uint32_t v = 0; while (getrandom(&v, sizeof v, 0) != (ssize_t)sizeof v) {} return v; }
H void arc4random_buf(void *buf, size_t n) {
    unsigned char *p = buf;
    while (n) { ssize_t r = getrandom(p, n, 0); if (r > 0) { p += r; n -= (size_t)r; } }
}
H uint32_t arc4random_uniform(uint32_t bound) {
    if (bound < 2) return 0;
    uint32_t min = -bound % bound, r;
    do { r = arc4random(); } while (r < min);
    return r % bound;
}
