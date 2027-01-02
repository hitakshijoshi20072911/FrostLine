# Core library: everything except the command-line entry point, so tests can link it.
add_library(
  frostline_core STATIC
  src/map.cpp
  src/map_generator.cpp
  src/game.cpp
  src/protocol.cpp
  src/referee.cpp
  src/match_spec.cpp
  src/process_controller.cpp
)
target_include_directories(frostline_core PUBLIC include)
target_link_libraries(frostline_core PUBLIC frostline_json PRIVATE reproc++)
target_compile_definitions(frostline_core PUBLIC FROSTLINE_VERSION="${PROJECT_VERSION}")
frostline_configure_target(frostline_core)

add_executable(frostline-engine src/main.cpp)
target_link_libraries(frostline-engine PRIVATE frostline_core)
frostline_configure_target(frostline-engine)

if(FROSTLINE_BUILD_TESTS)
  add_executable(
    frostline-engine-tests
    tests/test_main.cpp
    tests/test_map.cpp
    tests/test_map_generator.cpp
    tests/test_game.cpp
    tests/test_protocol.cpp
    tests/test_referee.cpp
  )
  target_link_libraries(frostline-engine-tests PRIVATE frostline_core frostline_doctest)
  target_compile_definitions(frostline-engine-tests PRIVATE FROSTLINE_REPO_ROOT="${PROJECT_SOURCE_DIR}")
  frostline_configure_target(frostline-engine-tests)
  # doctest's assertion macros expand to __COUNTER__ inside our test files, and Clang 22+
  # reports that under -Wpedantic as a "C2y extension". It is supported by every compiler
  # we build with, so silence that one warning for the tests only (older compilers lack
  # the warning, hence the check; GCC accepts any -Wno-* flag, so test the positive form).
  include(CheckCXXCompilerFlag)
  check_cxx_compiler_flag(-Wc2y-extensions FROSTLINE_HAS_C2Y_EXTENSIONS_WARNING)
  if(FROSTLINE_HAS_C2Y_EXTENSIONS_WARNING)
    target_compile_options(frostline-engine-tests PRIVATE -Wno-c2y-extensions)
  endif()
  add_test(NAME engine-unit-tests COMMAND frostline-engine-tests)
  set_tests_properties(engine-unit-tests PROPERTIES TIMEOUT 120)
endif()
