#!/bin/sh
set -eu
A=$HOME/w
SRC=$A/llama/llama.cpp
export PATH="$A/bin:$PATH" ZIG_GLOBAL_CACHE_DIR=$A/zcache ZIG_LOCAL_CACHE_DIR=$A/zcache
for v in "i8mm generic+v8_2a+dotprod+fullfp16+i8mm" "dotprod cortex_a76"; do
  set -- $v
  B=$A/llama/build-$1
  rm -rf "$B"
  cmake -S $SRC -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=zcc -DCMAKE_CXX_COMPILER=zcxx -DCMAKE_AR=$A/bin/zar -DCMAKE_RANLIB=$A/bin/zranlib \
    -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64 \
    -DCMAKE_EXE_LINKER_FLAGS=-static -DBUILD_SHARED_LIBS=OFF -DGGML_BACKEND_DL=OFF -DGGML_OPENMP=OFF \
    -DGGML_NATIVE=OFF -DCMAKE_C_FLAGS=-mcpu=$2 -DCMAKE_CXX_FLAGS=-mcpu=$2 -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_TESTS=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF > "$B.cfg.log" 2>&1 || { tail -30 "$B.cfg.log"; exit 1; }
  cmake --build "$B" -j 4 --target llama-server > "$B.log" 2>&1 || { tail -30 "$B.log"; exit 1; }
  cp "$B/bin/llama-server" $A/llama/llama-server-$1
  ls -la $A/llama/llama-server-$1
done
echo LLAMA_DONE
