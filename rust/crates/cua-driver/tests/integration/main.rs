// SPDX-License-Identifier: MIT
// Consolidated integration test harness (RUST-037).

/// Execute a test in a fresh child process of this test binary so tests that
/// mutate process-wide environment variables (e.g. `HOME`) remain strictly
/// isolated under `cargo test` without multiplying integration test binaries.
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
mod atspi_listener_startup_test;
mod broken_pipe_cli_test;
mod command_help_cli_test;
mod compatibility_contract_test;
#[cfg(unix)]
mod connect_other_driver_cli_test;
mod daemon_required_test;
mod embedded_host_sdk_mcp_test;
mod extension_manager_cli_test;
mod get_guide_mcp_test;
mod hermes_skills_cli_test;
#[cfg(target_os = "linux")]
mod hyprland_overlay_focus_test;
#[cfg(target_os = "windows")]
mod launch_app_standard_user_test;
mod mcp_config_skills_cli_test;
mod multicall_cli_test;
#[cfg(target_os = "windows")]
mod named_pipe_instance_recovery_test;
mod perception_cli_test;
mod perception_worker_protocol_test;
mod permission_policy_startup_test;
mod permission_prompt_authorization_test;
mod permissions_cli_test;
#[cfg(any(target_os = "linux", target_os = "macos", target_os = "windows"))]
mod policy_tools_list_test;
mod private_worker_test;
mod protocol_element_token_test;
#[cfg(any(target_os = "macos", target_os = "windows"))]
mod protocol_handshake_test;
#[cfg(any(target_os = "macos", target_os = "windows"))]
mod protocol_media_test;
#[cfg(any(unix, target_os = "windows"))]
mod protocol_proxy_recovery_test;
#[cfg(any(target_os = "linux", target_os = "macos", target_os = "windows"))]
mod protocol_schema_test;
#[cfg(any(target_os = "macos", target_os = "windows"))]
mod protocol_session_test;
#[cfg(target_os = "linux")]
mod protocol_set_value_compat_test;
#[cfg(any(target_os = "macos", target_os = "windows"))]
mod protocol_tools_call_test;
mod recording_cli_test;
mod release_channel_cli_test;
mod removed_tool_docs_test;
#[cfg(any(target_os = "macos", target_os = "windows", target_os = "linux"))]
mod removed_tool_protocol_test;
mod schema_consistency_test;
mod selftest_cli_test;
#[cfg(any(target_os = "linux", target_os = "macos", target_os = "windows"))]
mod session_capture_scope_test;
#[cfg(target_os = "macos")]
mod spaces_bundled_update_cli_test;
#[cfg(any(unix, target_os = "windows"))]
mod status_pid_file_cli_test;
mod testkit_host_state_isolation_test;
mod transport_config_persistence_test;
#[cfg(any(unix, target_os = "windows"))]
mod unknown_option_cli_test;
#[cfg(any(target_os = "linux", target_os = "macos", target_os = "windows"))]
mod visual_transport_contract_test;
