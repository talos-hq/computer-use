// SPDX-License-Identifier: MIT

use std::os::unix::fs::PermissionsExt;

#[test]
fn video_uses_the_nested_session_created_after_registration() {
    if crate::run_in_fresh_process(
        "recording_wiring_nested_wayland::video_uses_the_nested_session_created_after_registration",
    ) {
        return;
    }
    use cua_driver_core::env_key::EnvKey;
    EnvKey::Display.remove_process();
    EnvKey::WaylandDisplay.remove_process();
    EnvKey::CuaWaylandNest.remove_process();
    let _registry = platform_linux::register_tools();
    let directory = tempfile::tempdir().unwrap();
    let compositor = directory.path().join("compositor");
    std::fs::write(
        &compositor,
        "#!/bin/sh\n: > \"$XDG_RUNTIME_DIR/wayland-1\"\n",
    )
    .unwrap();
    std::fs::set_permissions(&compositor, std::fs::Permissions::from_mode(0o700)).unwrap();
    EnvKey::XdgRuntimeDir.set_process(directory.path());
    EnvKey::DbusSessionBusAddress.set_process(format!(
        "unix:path={}/missing-bus",
        directory.path().display()
    ));
    EnvKey::CuaWaylandNest.set_process("1");
    EnvKey::CuaWaylandNestCompositor.set_process(compositor);
    EnvKey::CuaDriverRsEnableWayland.set_process("1");
    platform_linux::wayland::ensure_nested_session();
    assert_eq!(EnvKey::WaylandDisplay.read().unwrap(), "wayland-1");
    EnvKey::Path.set_process(directory.path());
    let error = match cua_driver_core::video::start_video(&directory.path().join("recording.mp4")) {
        Ok(video) => {
            let _ = video.stop();
            panic!("video cannot start without a recorder executable");
        }
        Err(error) => error.to_string(),
    };
    assert!(error.contains("wf-recorder not found"), "{error}");
}
