cmake_minimum_required(VERSION 3.8)
project(sbr_control)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(sensor_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)
find_package(nav_msgs REQUIRED)
find_package(std_msgs REQUIRED)
find_package(sbr_msgs REQUIRED)

add_library(balance_lib STATIC
  src/pid.cpp
  src/balance_controller.cpp
)

target_include_directories(balance_lib PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include>
)

target_compile_features(balance_lib PUBLIC cxx_std_17)

add_executable(balance_controller_node
  src/balance_controller_node.cpp
)

target_link_libraries(balance_controller_node
  balance_lib
  rclcpp::rclcpp
  ${sensor_msgs_TARGETS}
  ${geometry_msgs_TARGETS}
  ${nav_msgs_TARGETS}
  ${std_msgs_TARGETS}
  ${sbr_msgs_TARGETS}
)

install(TARGETS balance_lib balance_controller_node
  DESTINATION lib/${PROJECT_NAME}
)

install(DIRECTORY include/
  DESTINATION include
)

if(BUILD_TESTING)
  find_package(ament_cmake_gtest REQUIRED)

  ament_add_gtest(test_balance test/test_balance_controller.cpp)
  target_link_libraries(test_balance balance_lib)

  ament_add_gtest(test_pid test/test_pid.cpp)
  target_link_libraries(test_pid balance_lib)
endif()

ament_package()
