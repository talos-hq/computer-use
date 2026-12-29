// SPDX-License-Identifier: MIT
// Consolidated integration test harness (RUST-037).

/// Execute a test in a fresh child process of this test binary so tests that
/// mutate process-wide environment variables or D-Bus/AT-SPI singletons remain
/// strictly isolated under `cargo test` without multiplying test binaries.
#[cfg(target_os = "linux")]
pub(crate) fn run_in_fresh_process(test_path: &str) -> bool {
    use cua_driver_core::env_key::{CommandEnvExt as _, EnvKey};
    if EnvKey::CuaTestInSubprocess.is_set() {
        return false;
    }
    let exe = std::env::current_exe().expect("current test executable");
    let output = std::process::Command::new(exe)
        .args(["--exact", test_path, "--nocapture"])
        .env_key(EnvKey::CuaTestInSubprocess, "1")
        .output()
        .expect("spawn isolated test subprocess");
    assert!(
        output.status.success(),
        "isolated test `{test_path}` failed (status={:?}):\n--- stdout ---\n{}\n--- stderr ---\n{}",
        output.status,
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr),
    );
    true
}

#[cfg(target_os = "linux")]
mod common;
#[cfg(target_os = "linux")]
mod recording_wiring;

#[cfg(target_os = "linux")]
mod atspi_option_pick;
#[cfg(target_os = "linux")]
mod background_hotkey_xorg;
#[cfg(target_os = "linux")]
mod background_menu_xorg;
#[cfg(target_os = "linux")]
mod background_scroll_xorg;
#[cfg(target_os = "linux")]
mod click_input_x11;
#[cfg(target_os = "linux")]
mod key_input_x11;
#[cfg(target_os = "linux")]
mod kwin_helper_contract;
#[cfg(target_os = "linux")]
mod mpx_pool_xorg;
#[cfg(target_os = "linux")]
mod portal_screenshot_cascade;
#[cfg(target_os = "linux")]
mod recording_wiring_nested_wayland;
#[cfg(target_os = "linux")]
mod recording_wiring_register_tools;
#[cfg(target_os = "linux")]
mod recording_wiring_with_cursor;
#[cfg(not(target_os = "linux"))]
mod removed_screenshot_registry;
#[cfg(target_os = "linux")]
mod set_value_fallback;
#[cfg(not(target_os = "linux"))]
mod stub_menu_registry;
#[cfg(target_os = "linux")]
mod type_text_bench_x11;
#[cfg(target_os = "linux")]
mod virtual_keyboard_xorg;
