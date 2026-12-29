// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Cua AI, Inc.

use std::process::Command;

use cua_driver_sdk::{
    ConfiguredDriverOptions, CuaDriver, RuntimeAuthorizationOptions, SessionPermissionMode,
};

fn options(allowed_modes: Vec<SessionPermissionMode>) -> ConfiguredDriverOptions {
    ConfiguredDriverOptions {
        claude_code_compatibility: false,
        authorization: RuntimeAuthorizationOptions {
            allowed_modes,
            compatibility_mode: SessionPermissionMode::Standard,
            compatibility_capability_manifest_path: None,
            compatibility_bounded_manifest_path: None,
            unrestricted_acknowledged: true,
            max_session_ttl_seconds: 60,
            max_idle_ttl_seconds: 30,
        },
    }
}

#[test]
fn child_configuration_probe() {
    let Some(case) = cua_driver_core::env_key::EnvKey::CuaDriverSdkConfigurationProbe.read() else {
        return;
    };
    let result = match case.as_str() {
        "matching" | "conflicting_mode" => {
            CuaDriver::create_configured(options(vec![SessionPermissionMode::Standard]))
        }
        "managed_disable" => CuaDriver::create_configured(options(vec![
            SessionPermissionMode::Standard,
            SessionPermissionMode::Unrestricted,
        ])),
        other => panic!("unknown probe case {other}"),
    };

    match case.as_str() {
        "matching" => {
            if let Err(error) = result {
                panic!("matching environment was rejected: {error}");
            }
        }
        "conflicting_mode" | "managed_disable" => {
            assert!(result.is_err(), "contradictory environment was accepted")
        }
        _ => unreachable!(),
    }
}

fn run_probe(case: &str, environment: &[(&str, &str)]) {
    let mut command = Command::new(std::env::current_exe().expect("current test executable"));
    use cua_driver_core::env_key::{CommandEnvExt as _, EnvKey};
    command
        .args(["--exact", "child_configuration_probe", "--nocapture"])
        .env_key(EnvKey::CuaDriverSdkConfigurationProbe, case)
        .env_key_remove(EnvKey::CuaDriverPermissionMode)
        .env_key_remove(EnvKey::CuaDriverDangerouslyBypassApprovals)
        .env_key_remove(EnvKey::CuaDriverDisableUnrestricted)
        .env_key_remove(EnvKey::CuaDriverCapabilityManifestFile)
        .env_key_remove(EnvKey::CuaDriverCapabilityManifestApproved)
        .env_key_remove(EnvKey::CuaDriverSessionPolicyFile)
        .env_key_remove(EnvKey::CuaDriverSessionPolicyApproved);
    for (name, value) in environment {
        command.env_pair(name, value);
    }
    let output = command.output().expect("run configuration probe");
    assert!(
        output.status.success(),
        "configuration probe {case} failed:\nstdout:\n{}\nstderr:\n{}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr),
    );
}

#[test]
fn explicit_runtime_configuration_rejects_contradictory_environment() {
    run_probe("matching", &[("CUA_DRIVER_PERMISSION_MODE", "standard")]);
    run_probe(
        "conflicting_mode",
        &[
            ("CUA_DRIVER_PERMISSION_MODE", "unrestricted"),
            ("CUA_DRIVER_DANGEROUSLY_BYPASS_APPROVALS", "1"),
        ],
    );
    run_probe(
        "managed_disable",
        &[("CUA_DRIVER_DISABLE_UNRESTRICTED", "1")],
    );
}
