// SPDX-License-Identifier: MIT
// Consolidated integration test harness (RUST-037).

mod agent_cursor_showcase_test;
#[cfg(target_os = "windows")]
mod agent_cursor_windows_test;
mod authorized_live_jev_use_demo_test;
#[cfg(target_os = "macos")]
mod bring_to_front_macos_test;
#[cfg(any(target_os = "windows", target_os = "macos", target_os = "linux"))]
mod capture_contract_test;
#[cfg(any(target_os = "windows", target_os = "linux"))]
mod computer_history_cross_platform_test;
#[cfg(target_os = "macos")]
mod computer_history_macos_test;
#[cfg(any(target_os = "windows", target_os = "macos", target_os = "linux"))]
mod cross_platform_behavior_test;
#[cfg(target_os = "linux")]
mod desktop_scope_linux_test;
#[cfg(target_os = "macos")]
mod desktop_scope_macos_test;
#[cfg(target_os = "windows")]
mod desktop_scope_windows_test;
#[cfg(any(target_os = "windows", target_os = "macos", target_os = "linux"))]
mod e2e_environment_preflight_test;
#[cfg(target_os = "macos")]
mod frontmost_app_macos_test;
#[cfg(target_os = "macos")]
mod harness_appkit_test;
#[cfg(target_os = "linux")]
mod harness_gtk3_test;
#[cfg(target_os = "linux")]
mod harness_gtk4_test;
#[cfg(target_os = "windows")]
mod harness_libreoffice_test;
#[cfg(target_os = "macos")]
mod harness_swiftui_test;
#[cfg(target_os = "windows")]
mod harness_web_test;
#[cfg(target_os = "windows")]
mod harness_winui3_test;
#[cfg(target_os = "windows")]
mod harness_wpf_test;
#[cfg(target_os = "linux")]
mod hyprland_foreground_test;
#[cfg(target_os = "linux")]
mod hyprland_native_observation_test;
#[cfg(target_os = "macos")]
mod installed_app_calculator_macos_test;
#[cfg(target_os = "macos")]
mod installed_app_launch_macos_test;
#[cfg(target_os = "windows")]
mod installed_app_notepad_windows_test;
#[cfg(target_os = "macos")]
mod installed_app_textedit_macos_test;
#[cfg(target_os = "linux")]
mod kwin_logical_frame_test;
#[cfg(target_os = "linux")]
mod kwin_native_capture_test;
#[cfg(target_os = "windows")]
mod launch_windows_test;
#[cfg(target_os = "macos")]
mod macos_capture_environment_test;
#[cfg(any(target_os = "windows", target_os = "macos", target_os = "linux"))]
mod perception_capture_loop_test;
#[cfg(target_os = "linux")]
mod perception_s1_decision_loop_test;
#[cfg(target_os = "macos")]
mod screen_sharing_macos_test;
mod standalone_browser_behavior_test;
#[cfg(target_os = "macos")]
mod tk_pointer_click_macos_test;
#[cfg(target_os = "linux")]
mod wayland_overlay_idle_test;
#[cfg(target_os = "linux")]
mod wayland_presentation_latency_test;
#[cfg(target_os = "linux")]
mod x11_foreground_restore_linux_test;
#[cfg(target_os = "linux")]
mod x11_unpublished_pid_linux_test;
