# Compiler command line and diagnostics

## Implemented command line

| Invocation | Exit | stdout | stderr |
| --- | --- | --- | --- |
| `tiforec` or `tiforec --version` | 0 | `Tifore Compiler v<VERSION>` | empty |
| `tiforec --help` | 0 | `Usage: tiforec [--help \| --version]` | empty |
| Unsupported arguments, including a source path | 2 | empty | `error[TFR0001]: unsupported arguments` and usage on the next line |

Each printed line ends with a newline. CTest checks the three supported invocations
and an unknown option. The numeric version comes from the root CMake project.
The generated header lives in the build tree. No source file is opened yet.

## Proposed contract for review

Reserve exit 1 for source or input errors, 2 for invalid command usage and 3 for
an internal compiler failure. Send diagnostics to stderr. Keep ordinary output
on stdout. A warning alone should leave the command successful.

Possible future cases include a missing file (`error[TFR1001]: cannot open file`),
an invalid token (`example.tfr:2:5: error[TFR2001]: unexpected character`) and
an internal failure (`error[TFR9001]: internal compiler error`). A valid file
should return 0. None of these source cases is implemented.

Before implementing the reader, decide how to handle UTF-8, BOM, invalid bytes,
CRLF, tabs and multibyte column offsets. The example uses one-based positions.
Each accepted rule needs a success case, a boundary case and a regression test.
