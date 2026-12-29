// SPDX-License-Identifier: MIT

use super::recording_wiring;
#[tokio::test]
async fn registration_installs_recording_support() {
    if crate::run_in_fresh_process(
        "recording_wiring_register_tools::registration_installs_recording_support",
    ) {
        return;
    }
    std::env::remove_var("DISPLAY");
    std::env::remove_var("WAYLAND_DISPLAY");
    std::env::remove_var("CUA_WAYLAND_NEST");
    recording_wiring::assert_recording_wired(platform_linux::register_tools()).await;
}
