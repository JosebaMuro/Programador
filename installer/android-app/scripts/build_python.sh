#!/bin/sh
set -eu
A=$HOME/w; P=$A/prefix
export PKG_CONFIG_LIBDIR=$P/lib/pkgconfig PKG_CONFIG_PATH=
export PATH="$A/bin:$PATH" ZIG_GLOBAL_CACHE_DIR=$A/zcache ZIG_LOCAL_CACHE_DIR=$A/zcache
cd $A/src/Python-3.12.3
make distclean >/dev/null 2>&1 || true
cat > config.site <<CS
ac_cv_file__dev_ptmx=yes
ac_cv_file__dev_ptc=no
ac_cv_buggy_getaddrinfo=no
py_cv_module_readline=n/a
py_cv_module__curses=n/a
py_cv_module__curses_panel=n/a
py_cv_module__dbm=n/a
py_cv_module__gdbm=n/a
py_cv_module__uuid=n/a
py_cv_module__tkinter=n/a
py_cv_module_nis=n/a
py_cv_module__crypt=n/a
py_cv_module_xxlimited=n/a
py_cv_module_xxlimited_35=n/a
py_cv_module__testcapi=n/a
py_cv_module__testinternalcapi=n/a
py_cv_module__testbuffer=n/a
py_cv_module__testimportmultiple=n/a
py_cv_module__testmultiphase=n/a
py_cv_module__testsinglephase=n/a
py_cv_module__ctypes_test=n/a
py_cv_module_xxsubtype=n/a
CS
CONFIG_SITE=$PWD/config.site ./configure --host=aarch64-linux-musl --build=x86_64-linux-gnu \
  --with-build-python=python3.12 --disable-shared --disable-test-modules --without-ensurepip \
  --with-openssl=$P --prefix=/cf MODULE_BUILDTYPE=static \
  CC=zcc CXX=zcxx AR=zar RANLIB=zranlib READELF=true \
  CFLAGS="-O2" CPPFLAGS="-I$P/include" LDFLAGS="-static -L$P/lib" \
  ZLIB_CFLAGS="-I$P/include" ZLIB_LIBS="-L$P/lib -lz" BZIP2_CFLAGS="-I$P/include" BZIP2_LIBS="-L$P/lib -lbz2" \
  LIBLZMA_CFLAGS="-I$P/include" LIBLZMA_LIBS="-L$P/lib -llzma" LIBFFI_CFLAGS="-I$P/include" LIBFFI_LIBS="-L$P/lib -lffi" \
  LIBSQLITE3_CFLAGS="-I$P/include" LIBSQLITE3_LIBS="-L$P/lib -lsqlite3" > $A/py-cfg.log 2>&1 || { tail -30 $A/py-cfg.log; exit 1; }
make -j4 python > $A/py-make.log 2>&1 || { tail -40 $A/py-make.log; exit 1; }
file python
echo PY_DONE
