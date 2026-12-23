# Compiler command line and diagnostics

## Implemented command line

| Invocation | Exit | stdout | stderr |
| --- | --- | --- | --- |
| `tiforec` or `tiforec --version` | 0 | `Tifore Compiler v<VERSION>` | empty |
| `tiforec --help` | 0 | `Usage: tiforec [--help \| --version]` | empty |
| Unsupported arguments, including a source path | 2 | empty | `error[TFR0001]: unsupported arguments` and usage on the next line |

Each printed line ends with a newline. CTest checks the three supported invocations,
an unknown option, an empty argument and multiple arguments. The numeric version comes from the root CMake project.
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


## Reader acceptance cases for discussion

The current CLI still rejects source paths. Keep the existing CLI tests passing
when adding the reader, then add a separate test for each new behavior below.
The source cases and the sample codes are proposals until the reader is reviewed.

| Input or condition | Proposed result | Test to add |
| --- | --- | --- |
| Readable input | Reader succeeds and sends no text to stdout | Compare the input bytes and returned text |
| Empty file | Reader succeeds, grammar checks remain separate | No out-of-bounds access at EOF |
| Missing file | Exit 1 and a diagnostic on stderr with the path | Use a path that does not exist |
| Read fails after open | Exit 1 with a read error distinct from a missing file | Use a failing stream fixture |
| Invalid option or extra argument | Exit 2 and usage on stderr | Keep the current CLI cases |
| Internal failure | Exit 3 and an internal diagnostic | Simulate a controlled failure without a crash |

Decide the encoding, BOM handling, newline normalization, tab alignment and
column units with the first source example. For a known source location, try
`path:line:column: error[code]: message`. Omit unknown coordinates on file errors.
Test CRLF and a multibyte character before the reported position. Keep warnings
separate from errors and reserve program output for stdout.
