#include "tifore/version.hpp"

#include <iostream>
#include <string_view>

int main(int argc, char* argv[]) {
    constexpr std::string_view usage = "Usage: tiforec [--help | --version]\n";
    if (argc == 1 || (argc == 2 && std::string_view{argv[1]} == "--version")) {
        std::cout << "Tifore Compiler v" << tifore::version << '\n';
        return 0;
    }
    if (argc == 2 && std::string_view{argv[1]} == "--help") {
        std::cout << usage;
        return 0;
    }
    std::cerr << "error[TFR0001]: unsupported arguments\n" << usage;
    return 2;
}
