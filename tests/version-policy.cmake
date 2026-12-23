cmake_minimum_required(VERSION 4.5.2)
include("${CMAKE_CURRENT_LIST_DIR}/../cmake/TiforeVersion.cmake")

if(DEFINED REJECT)
    tifore_version("1.2.3" "${REJECT}" actual)
    message(FATAL_ERROR "Unexpected acceptance")
endif()

foreach(suffix IN ITEMS "" alpha.1 beta.10 rc.1 nightly.20000229.1 nightly.20240809.2
        nightly.20240229.5 nightly.20261231.100)
    tifore_version("1.2.3" "${suffix}" actual)
    set(expected "1.2.3")
    if(NOT suffix STREQUAL "")
        string(APPEND expected "-${suffix}")
    endif()
    if(NOT actual STREQUAL expected)
        message(FATAL_ERROR "Expected ${expected}, got ${actual}")
    endif()
endforeach()

string(REPEAT "1" 76 too_long)
foreach(bad IN ITEMS rc.0 beta.01 alpha.-1 stable nightly.19000229.1 nightly.20260229.1
        nightly.20260001.1 nightly.20261301.1 nightly.20260431.1 nightly.20261200.1
        nightly.20261232.1 nightly.20260101.0 nightly.20260101.01 "rc.${too_long}")
    execute_process(COMMAND "${CMAKE_COMMAND}" "-DREJECT=${bad}" -P "${CMAKE_CURRENT_LIST_FILE}"
        TIMEOUT 15 RESULT_VARIABLE code ERROR_VARIABLE error)
    if(code STREQUAL "0" OR NOT error MATCHES "Invalid TIFORE_PRERELEASE")
        message(FATAL_ERROR "Expected rejection of ${bad}, got [${error}]")
    endif()
endforeach()
message(STATUS "Version policy passed")
