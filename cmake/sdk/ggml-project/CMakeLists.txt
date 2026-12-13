cmake_minimum_required(VERSION 3.24)
project(aoidos_ggml_component LANGUAGES NONE)

# llama.cpp 内的 GGML 子树缺少独立上游构建使用的 ggml.pc.in。
add_subdirectory("${AOIDOS_GGML_SOURCE}" ggml)
