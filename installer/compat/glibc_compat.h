/* Binarios Linux portables: evita que el compilador enlace versiones de símbolos de glibc ≥ 2.35
   (Ubuntu 24.04 compila con glibc 2.39). Se incluye a la fuerza (-include) en C y C++. */
#pragma once
#if defined(__linux__) && !defined(__ANDROID__)
#include <features.h>
#if defined(__x86_64__)
__asm__(".symver fmod,fmod@GLIBC_2.2.5");
__asm__(".symver fmodf,fmodf@GLIBC_2.2.5");
#elif defined(__aarch64__)
__asm__(".symver fmod,fmod@GLIBC_2.17");
__asm__(".symver fmodf,fmodf@GLIBC_2.17");
#endif
#endif
