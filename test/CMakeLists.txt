cmake_minimum_required (VERSION 3.8)

add_executable (test1
  "test.cpp" "testApproxMerge.cpp" "testVarScoreQuantification.h" "testVarScoreQuantification.cpp" "testApproxMerge.h" "testApproxMerge.cpp" "testApproxVarElim.h" "testApproxVarElim.cpp" "testAve2.cpp")
target_link_libraries (test1 oct_22_lib var_score_lib blif_solve_lib factor_graph dd mustool)
add_test (NAME test1 COMMAND test1)
add_definitions(-DUMCSMUS -DNOSMT -DNOLTL)

add_executable (cnf_dump_test
  "cnf_dump_test.cpp" "random_bdd_generator.cpp")
target_link_libraries (cnf_dump_test var_score_lib blif_solve_lib factor_graph dd)

add_executable (clipping_and_abstract_test
  "clipping_and_abstract_test.cpp" "random_bdd_generator.cpp")
target_link_libraries(clipping_and_abstract_test blif_solve_lib factor_graph dd)

# jan_24 preprocessing regression tests (kissat_preprocess / kissat_dump_cnf, remove_unaries)
# Set BFSS_BIN in the environment to also test the BFSS readCnf -> remove_unaries chain.
find_package (Python3 COMPONENTS Interpreter)
if (Python3_Interpreter_FOUND)
  add_test (NAME jan_24_preprocess
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/test_jan_24_preprocess.py
            --bin-dir $<TARGET_FILE_DIR:kissat_preprocess>)
endif ()
