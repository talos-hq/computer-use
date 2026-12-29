// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Cua AI, Inc.

//! `cua-driver permissions` reports usage errors with the documented exit code.

use cua_driver_core::env_key::CommandEnvExt as _;
use std::process::{Command, Stdio};

#[test]
fn permissions_unknown_subcommand_is_a_usage_error() {
    let home = tempfile::tempdir().unwrap();
    let output = Command::new(env!("CARGO_BIN_EXE_computer-use"))
        .args(["permissions", "bogus"])
        .stdin(Stdio::null())
        .env_key(cua_driver_core::env_key::EnvKey::Home, home.path())
        .env_key(
            cua_driver_core::env_key::EnvKey::CuaDriverRsHome,
            home.path(),
        )
        .env_key(
            cua_driver_core::env_key::EnvKey::CuaDriverRsTelemetryEnabled,
            "0",
        )
        .output()
        .expect("run cua-driver permissions with an unknown subcommand");
    assert_eq!(output.status.code(), Some(64));
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(
        stderr.contains("unknown permissions subcommand 'bogus'"),
        "stderr={stderr}"
    );
    assert!(stderr.contains("Valid: status, grant."), "stderr={stderr}");
}
