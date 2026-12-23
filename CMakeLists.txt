cmake_minimum_required(VERSION 4.5.2)

project(Tifore VERSION 0.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 26)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

include(CTest)
include(cmake/CompilerWarnings.cmake)

set(TIFORE_PRERELEASE "" CACHE STRING "Optional alpha.N, beta.N, rc.N or nightly.YYYYMMDD.N")
set(TIFORE_VERSION "${PROJECT_VERSION}")
if(NOT TIFORE_PRERELEASE STREQUAL "")
    if(NOT TIFORE_PRERELEASE MATCHES "^((alpha|beta|rc)[.][1-9][0-9]*|nightly[.][1-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][.][1-9][0-9]*)$")
        message(FATAL_ERROR "Invalid TIFORE_PRERELEASE")
    endif()
    string(APPEND TIFORE_VERSION "-${TIFORE_PRERELEASE}")
endif()
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/version.txt" "${TIFORE_VERSION}\n")
install(FILES LICENSE "${CMAKE_CURRENT_BINARY_DIR}/version.txt" DESTINATION .)

add_subdirectory(compiler)

if(BUILD_TESTING)
    add_test(NAME tiforec.smoke
        COMMAND "${CMAKE_COMMAND}"
            "-DTIFOREC=$<TARGET_FILE:tiforec>"
            "-DEXPECTED_VERSION=${TIFORE_VERSION}"
            -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/compiler-smoke.cmake"
    )
    function(tifore_cli_test case_name argument)
        add_test(NAME tiforec.${case_name}
            COMMAND "${CMAKE_COMMAND}"
                "-DTIFOREC=$<TARGET_FILE:tiforec>"
                "-DEXPECTED_VERSION=${TIFORE_VERSION}"
                "-DCASE=${case_name}" "-DARG=${argument}"
                -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/compiler-cli.cmake"
        )
    endfunction()
    tifore_cli_test(version --version)
    tifore_cli_test(help --help)
    tifore_cli_test(unknown --unknown)

    option(TIFORE_TEST_WARNINGS "Enable the isolated negative warning probe" OFF)
    if(TIFORE_TEST_WARNINGS)
        file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/tiforec-path-$<CONFIG>.txt"
            CONTENT "$<TARGET_FILE:tiforec>")
        add_executable(warning_probe EXCLUDE_FROM_ALL tests/warning-probe.cpp)
        tifore_quality(warning_probe)
    endif()
endif()
