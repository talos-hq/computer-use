// SPDX-License-Identifier: MIT

use super::recording_wiring;
#[tokio::test]
async fn registration_installs_recording_support() {
    if crate::run_in_fresh_process(
        "recording_wiring_register_tools::registration_installs_recording_support",
    ) {
        return;
    }
    use cua_driver_core::env_key::EnvKey;
    EnvKey::Display.remove_process();
    EnvKey::WaylandDisplay.remove_process();
    EnvKey::CuaWaylandNest.remove_process();
    recording_wiring::assert_recording_wired(platform_linux::register_tools()).await;
}
