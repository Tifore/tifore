# C++ quality checks

`tifore_quality(tiforec)` applies warnings privately to that target. MSVC gets
`/W4 /permissive-`. GCC, Clang and Apple Clang get `-Wall -Wextra -Wpedantic`.
Developers can build with warnings. CI and `tools/verify.py` enable
`TIFORE_WARNINGS_AS_ERRORS`. External dependencies do not inherit the options.

The local suite configures two disposable build directories and runs CTest.
It deliberately checks that an incorrect expected version fails the smoke test.
The isolated `warning_probe` target is excluded from normal builds. A diagnostic
must name `TIFORE_UNUSED_PROBE`. An unrelated compilation failure fails verification.
Use `python -B tools/verify.py --format` when clang-format is on PATH.

For additional analysis with a compatible LLVM toolchain and Ninja, try these
separate build directories. Sanitizers here are limited to Linux GCC and Clang.

```sh
cmake -S . -B build/tidy -G Ninja -DTIFORE_CLANG_TIDY=ON
cmake --build build/tidy
cmake -S . -B build/safe -DCMAKE_BUILD_TYPE=Debug -DTIFORE_SANITIZE=ON
cmake --build build/safe
ctest --test-dir build/safe --output-on-failure --no-tests=error
```

`.clang-tidy` selects a small set of checks. A successful configuration check
alone does not demonstrate that the analyzer parsed the C++26 source.
