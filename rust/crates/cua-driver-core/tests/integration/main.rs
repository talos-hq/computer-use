// SPDX-License-Identifier: MIT
// Consolidated integration test harness (RUST-037).

/// Execute a test in a fresh child process of this test binary so tests that
/// assert or mutate process-wide `OnceLock` hooks remain strictly isolated
/// under `cargo test` without multiplying integration test binaries.
pub(crate) fn run_in_fresh_process(test_path: &str) -> bool {
    if std::env::var_os("CUA_TEST_IN_SUBPROCESS").is_some() {
        return false;
    }
    let exe = std::env::current_exe().expect("current test executable");
    let output = std::process::Command::new(exe)
        .args(["--exact", test_path, "--nocapture"])
        .env("CUA_TEST_IN_SUBPROCESS", "1")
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

mod batch_nudge_dispatch;
mod contract_parity;
mod cursor_hook_inert;
mod cursor_hook_platform_support;
mod cursor_hook_registered;
mod get_guide_tool;
mod recording_action_timestamp;
mod recording_restart;
mod recording_semantic_evidence;
mod recording_shutdown_errors;
mod recording_transport_identity;
mod recording_turn_latency;
mod recovery_hints_dispatch;
mod session_lifecycle;
mod snapshot_dispatch_invariants;
mod snapshot_invariants;
mod tool_arguments_boundary;
