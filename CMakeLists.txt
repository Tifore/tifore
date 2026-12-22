cmake_minimum_required(VERSION 4.5.2)

project(Tifore VERSION 0.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 26)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

include(CTest)

add_subdirectory(compiler)

if(BUILD_TESTING)
    add_test(NAME tiforec.smoke
        COMMAND "${CMAKE_COMMAND}"
            "-DTIFOREC=$<TARGET_FILE:tiforec>"
            "-DEXPECTED_VERSION=${PROJECT_VERSION}"
            -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/compiler-smoke.cmake"
    )
endif()
