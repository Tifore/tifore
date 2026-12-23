if(NOT DEFINED TIFOREC OR NOT DEFINED EXPECTED_VERSION)
    message(FATAL_ERROR "TIFOREC and EXPECTED_VERSION are required")
endif()

execute_process(
    COMMAND "${TIFOREC}"
    RESULT_VARIABLE result
    OUTPUT_VARIABLE output
    ERROR_VARIABLE error_output
    TIMEOUT 10
)

if(NOT "${result}" STREQUAL "0")
    message(FATAL_ERROR "tiforec failed (${result}): ${error_output}")
endif()

string(REPLACE "\r\n" "\n" output "${output}")

if(NOT "${output}" STREQUAL "Tifore Compiler v${EXPECTED_VERSION}\n")
    message(FATAL_ERROR "Unexpected output: [${output}]")
endif()

if(NOT "${error_output}" STREQUAL "")
    message(FATAL_ERROR "Unexpected error output: [${error_output}]")
endif()
