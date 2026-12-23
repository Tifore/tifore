# Tifore

English | [Français](README.fr.md)

> Simple by design. Powerful by nature.

Tifore is a general-purpose, natively compiled programming language designed to be simple, performant, safe, and cross-platform.

Its goal is to enable developers to build desktop applications, servers, video games, simulations, and embedded systems.

## Goals

- Intuitive and readable syntax.
- High performance.
- Memory safety.
- LLVM-based native compilation.
- Compatibility with Windows, Linux, and macOS.
- Advanced control for developers who need it.

## Planned syntax example

```tifore
fn main() {
    println("Hello, World!");
}
```

## The compiler

The official Tifore compiler, `tiforec`, is being developed in C++26 using CMake and Ninja. LLVM is planned as its backend.

## Development status

Tifore is currently in its initial development stage. The build and debugging environment is operational on Windows.

The compiler cannot compile `.tfr` source files yet.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md). Run `python -B tools/verify.py` on Windows or `python3 -B tools/verify.py` on Linux and macOS for offline checks and isolated native builds.

After setup, run `git tifore` for the next step or see the optional [Tifore developer helper](docs/development/developer-tools.md). Standard Git Flow and GitHub workflows remain supported.

## License

Tifore is licensed under the Apache License 2.0. See [LICENSE](LICENSE) for details.
