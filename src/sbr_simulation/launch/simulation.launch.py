"""Spin up Gazebo, spawn the robot and start the balance controller.

Usage:
    ros2 launch sbr_simulation simulation.launch.py
    ros2 launch sbr_simulation simulation.launch.py use_rviz:=true
    ros2 launch sbr_simulation simulation.launch.py headless:=true
    ros2 launch sbr_simulation simulation.launch.py reset_upright:=false
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    IncludeLaunchDescription,
    RegisterEventHandler,
    TimerAction,
)
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit, OnProcessStart
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, LaunchConfiguration, PythonExpression
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    pkg_description = get_package_share_directory('sbr_description')
    pkg_simulation = get_package_share_directory('sbr_simulation')
    pkg_ros_gz_sim = get_package_share_directory('ros_gz_sim')

    xacro_file = os.path.join(pkg_description, 'urdf', 'sbr.urdf.xacro')
    controllers_file = os.path.join(
        pkg_simulation, 'config', 'controllers.yaml'
    )
    bridge_config = os.path.join(
        pkg_simulation, 'config', 'gz_bridge.yaml'
    )
    balance_params = os.path.join(
        pkg_simulation, 'config', 'sim_balance.yaml'
    )
    world_file = os.path.join(
        pkg_simulation, 'worlds', 'empty.sdf'
    )
    rviz_config = os.path.join(
        pkg_description, 'rviz', 'sbr.rviz'
    )

    use_rviz = LaunchConfiguration('use_rviz')
    headless = LaunchConfiguration('headless')
    reset_upright = LaunchConfiguration('reset_upright')

    robot_description = ParameterValue(
        Command([
            'xacro ', xacro_file,
            ' use_sim:=true',
            ' controllers_config:=', controllers_file,
        ]),
        value_type=str,
    )

    robot_state_publisher = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        output='screen',
        parameters=[
            {
                'robot_description': robot_description,
                'use_sim_time': True,
            }
        ],
    )

    # Gazebo arguments.
    # Always include world_file in both GUI and headless modes.
    gz_args = PythonExpression([
        "('-s -r -v 4 ' if '",
        headless,
        "'.lower() == 'true' else '-r -v 4 ')",
        " + '",
        world_file,
        "'",
    ])

    gz_sim = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(
                pkg_ros_gz_sim,
                'launch',
                'gz_sim.launch.py',
            )
        ),
        launch_arguments={
            'gz_args': gz_args,
        }.items(),
    )

    spawn_robot = Node(
        package='ros_gz_sim',
        executable='create',
        output='screen',
        arguments=[
            '-topic', 'robot_description',
            '-name', 'sbr',
            '-z', '0.06',
        ],
    )

    bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        output='screen',
        parameters=[
            {
                'config_file': bridge_config,
                'use_sim_time': True,
            }
        ],
    )

    # Static world -> odom so the world frame is fixed (grid in Foxglove).
    world_to_odom = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        output='screen',
        arguments=['--frame-id', 'world', '--child-frame-id', 'odom'],
        parameters=[{'use_sim_time': True}],
    )

    joint_state_broadcaster = Node(
        package='controller_manager',
        executable='spawner',
        arguments=[
            'joint_state_broadcaster',
            '--controller-manager',
            '/controller_manager',
        ],
    )

    wheel_effort_controller = Node(
        package='controller_manager',
        executable='spawner',
        arguments=[
            'wheel_effort_controller',
            '--controller-manager',
            '/controller_manager',
            '--param-file',
            controllers_file,
        ],
    )

    balance_controller = Node(
        package='sbr_control',
        executable='balance_controller_node',
        output='screen',
        parameters=[
            balance_params,
            {'use_sim_time': True},
        ],
        remappings=[
            ('/wheel_cmd', '/wheel_effort_controller/commands'),
        ],
    )

    # The robot falls over while the controllers are still loading (it gets
    # zero torque until balance_controller is up). Once the balancer runs,
    # put the robot back upright. The controller's tip-kill latch re-arms by
    # itself when |pitch| < recover_threshold.
    stand_up = ExecuteProcess(
        cmd=[
            'gz', 'service',
            '-s', '/world/empty/set_pose',
            '--reqtype', 'gz.msgs.Pose',
            '--reptype', 'gz.msgs.Boolean',
            '--timeout', '2000',
            '--req',
            'name: "sbr" '
            'position: {x: 0, y: 0, z: 0.06} '
            'orientation: {x: 0, y: 0, z: 0, w: 1}',
        ],
        output='screen',
        condition=IfCondition(reset_upright),
    )

    rviz = Node(
        package='rviz2',
        executable='rviz2',
        arguments=['-d', rviz_config],
        parameters=[
            {'use_sim_time': True},
        ],
        condition=IfCondition(use_rviz),
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            'use_rviz',
            default_value='false',
            description='Open RViz alongside Gazebo',
        ),
        DeclareLaunchArgument(
            'headless',
            default_value='false',
            description='Run Gazebo server-only (no GUI)',
        ),
        DeclareLaunchArgument(
            'reset_upright',
            default_value='true',
            description='Stand the robot back up once the balancer is running',
        ),

        robot_state_publisher,
        gz_sim,
        bridge,
        world_to_odom,
        spawn_robot,

        # Start controllers after the robot has spawned.
        RegisterEventHandler(
            OnProcessExit(
                target_action=spawn_robot,
                on_exit=[joint_state_broadcaster],
            )
        ),

        RegisterEventHandler(
            OnProcessExit(
                target_action=joint_state_broadcaster,
                on_exit=[wheel_effort_controller],
            )
        ),

        RegisterEventHandler(
            OnProcessExit(
                target_action=wheel_effort_controller,
                on_exit=[balance_controller],
            )
        ),

        # Once the balancer is running, wait 2 s and stand the robot up.
        RegisterEventHandler(
            OnProcessStart(
                target_action=balance_controller,
                on_start=[TimerAction(period=2.0, actions=[stand_up])],
            )
        ),

        rviz,
    ])