configure_file(include/tifore/version.hpp.in generated/tifore/version.hpp @ONLY)

add_executable(tiforec src/main.cpp)
target_include_directories(tiforec PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/generated")
tifore_quality(tiforec)
install(TARGETS tiforec RUNTIME DESTINATION bin)
