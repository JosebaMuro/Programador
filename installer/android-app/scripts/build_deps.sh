#!/bin/sh
set -eu
A=$HOME/w; P=$A/prefix
export PATH="$A/bin:$PATH" ZIG_GLOBAL_CACHE_DIR=$A/zcache ZIG_LOCAL_CACHE_DIR=$A/zcache
export CC=zcc CXX=zcxx AR=zar RANLIB=zranlib CFLAGS="-O2 -fPIC"
H="--host=aarch64-linux-musl --build=x86_64-linux-gnu --prefix=$P --disable-shared --enable-static"
mkdir -p $P/lib $P/include; cd $A/src
: zlib
: bz
: xz
(cd libffi-3.4.6 && { [ -f configure ] || ./autogen.sh >/dev/null 2>&1; } && ./configure $H --disable-docs --disable-multi-os-directory >/dev/null && make -j2 >/dev/null && make install >/dev/null) && echo "libffi ok"
(cd sqlite3-3.45.1 && { [ -f sqlite3.c ] || { CC=cc CFLAGS= ./configure >/dev/null && make sqlite3.c >/dev/null; }; } \
  && zcc -O2 -fPIC -DSQLITE_ENABLE_FTS5 -DSQLITE_THREADSAFE=1 -DSQLITE_OMIT_LOAD_EXTENSION -c sqlite3.c -o sqlite3.o \
  && zar rcs $P/lib/libsqlite3.a sqlite3.o && cp sqlite3.h sqlite3ext.h $P/include/) && echo "sqlite ok"
(cd openssl-3.0.13 && ./Configure linux-aarch64 no-shared no-tests no-module no-asm no-engine no-dso \
  --prefix=$P --openssldir=/system/etc/security --libdir=lib CC=zcc AR=zar RANLIB=zranlib >/dev/null \
  && make -j2 build_libs >/dev/null && make install_dev >/dev/null) && echo "openssl ok"
ls $P/lib; echo DEPS_DONE
