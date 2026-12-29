// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Cua AI, Inc.

//! Typed host OS, CPU architecture, and release target triples (STR-02).
//!
//! Replaces ad-hoc `std::env::consts::OS` / `ARCH` string formatting and
//! comparisons across `cua-driver`, `platform-linux`, and `cua-perception`.

use serde::{Deserialize, Serialize};
use std::fmt;
use std::str::FromStr;

/// Supported host operating system family.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum HostOs {
    Macos,
    Windows,
    Linux,
}

impl HostOs {
    /// Host operating system compiled into this binary.
    #[must_use]
    pub const fn current() -> Option<Self> {
        if cfg!(target_os = "macos") {
            Some(Self::Macos)
        } else if cfg!(target_os = "windows") {
            Some(Self::Windows)
        } else if cfg!(target_os = "linux") {
            Some(Self::Linux)
        } else {
            None
        }
    }

    /// Parse a Rust `std::env::consts::OS` token.
    #[must_use]
    pub fn from_rust_os(os: &str) -> Option<Self> {
        match os {
            "macos" => Some(Self::Macos),
            "windows" => Some(Self::Windows),
            "linux" => Some(Self::Linux),
            _ => None,
        }
    }

    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Macos => "macos",
            Self::Windows => "windows",
            Self::Linux => "linux",
        }
    }
}

impl fmt::Display for HostOs {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Supported host CPU architecture.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum HostArch {
    X86_64,
    Aarch64,
}

impl HostArch {
    /// Host architecture compiled into this binary.
    #[must_use]
    pub const fn current() -> Option<Self> {
        if cfg!(target_arch = "x86_64") {
            Some(Self::X86_64)
        } else if cfg!(target_arch = "aarch64") {
            Some(Self::Aarch64)
        } else {
            None
        }
    }

    /// Parse a Rust `std::env::consts::ARCH` token.
    #[must_use]
    pub fn from_rust_arch(arch: &str) -> Option<Self> {
        match arch {
            "x86_64" => Some(Self::X86_64),
            "aarch64" => Some(Self::Aarch64),
            _ => None,
        }
    }

    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::X86_64 => "x86_64",
            Self::Aarch64 => "aarch64",
        }
    }

    /// Debian/Ubuntu multiarch library tuple (`x86_64-linux-gnu` / `aarch64-linux-gnu`).
    #[must_use]
    pub const fn linux_gnu_multiarch(self) -> &'static str {
        match self {
            Self::X86_64 => "x86_64-linux-gnu",
            Self::Aarch64 => "aarch64-linux-gnu",
        }
    }
}

impl fmt::Display for HostArch {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Supported C/OS target ABI suffix.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub enum TargetAbi {
    Darwin,
    Msvc,
    Gnu,
    Musl,
}

impl TargetAbi {
    /// Host target ABI compiled into this binary.
    #[must_use]
    pub const fn current() -> Option<Self> {
        if cfg!(target_os = "macos") {
            Some(Self::Darwin)
        } else if cfg!(target_env = "msvc") {
            Some(Self::Msvc)
        } else if cfg!(target_env = "gnu") {
            Some(Self::Gnu)
        } else if cfg!(target_env = "musl") {
            Some(Self::Musl)
        } else {
            None
        }
    }

    #[must_use]
    pub fn from_rust_abi(os: HostOs, abi: &str) -> Option<Self> {
        match (os, abi) {
            (HostOs::Macos, "") => Some(Self::Darwin),
            (HostOs::Windows, "msvc") => Some(Self::Msvc),
            (HostOs::Linux, "gnu") => Some(Self::Gnu),
            (HostOs::Linux, "musl") => Some(Self::Musl),
            _ => None,
        }
    }
}

/// Supported release/extension Rust target triples.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize, Deserialize)]
pub enum TargetTriple {
    #[serde(rename = "x86_64-apple-darwin")]
    X86_64AppleDarwin,
    #[serde(rename = "aarch64-apple-darwin")]
    Aarch64AppleDarwin,
    #[serde(rename = "x86_64-pc-windows-msvc")]
    X86_64PcWindowsMsvc,
    #[serde(rename = "aarch64-pc-windows-msvc")]
    Aarch64PcWindowsMsvc,
    #[serde(rename = "x86_64-unknown-linux-gnu")]
    X86_64UnknownLinuxGnu,
    #[serde(rename = "aarch64-unknown-linux-gnu")]
    Aarch64UnknownLinuxGnu,
    #[serde(rename = "x86_64-unknown-linux-musl")]
    X86_64UnknownLinuxMusl,
    #[serde(rename = "aarch64-unknown-linux-musl")]
    Aarch64UnknownLinuxMusl,
}

impl TargetTriple {
    /// Target triple compiled into this binary.
    #[must_use]
    pub const fn current() -> Option<Self> {
        match (HostOs::current(), HostArch::current(), TargetAbi::current()) {
            (Some(os), Some(arch), Some(abi)) => Self::from_typed(os, arch, abi),
            _ => None,
        }
    }

    /// Construct a typed target triple from typed OS/arch/ABI components.
    #[must_use]
    pub const fn from_typed(os: HostOs, arch: HostArch, abi: TargetAbi) -> Option<Self> {
        match (os, arch, abi) {
            (HostOs::Macos, HostArch::X86_64, TargetAbi::Darwin) => Some(Self::X86_64AppleDarwin),
            (HostOs::Macos, HostArch::Aarch64, TargetAbi::Darwin) => Some(Self::Aarch64AppleDarwin),
            (HostOs::Windows, HostArch::X86_64, TargetAbi::Msvc) => Some(Self::X86_64PcWindowsMsvc),
            (HostOs::Windows, HostArch::Aarch64, TargetAbi::Msvc) => {
                Some(Self::Aarch64PcWindowsMsvc)
            }
            (HostOs::Linux, HostArch::X86_64, TargetAbi::Gnu) => Some(Self::X86_64UnknownLinuxGnu),
            (HostOs::Linux, HostArch::Aarch64, TargetAbi::Gnu) => {
                Some(Self::Aarch64UnknownLinuxGnu)
            }
            (HostOs::Linux, HostArch::X86_64, TargetAbi::Musl) => {
                Some(Self::X86_64UnknownLinuxMusl)
            }
            (HostOs::Linux, HostArch::Aarch64, TargetAbi::Musl) => {
                Some(Self::Aarch64UnknownLinuxMusl)
            }
            _ => None,
        }
    }

    /// Construct from raw `std::env::consts::{OS, ARCH}` + ABI string.
    #[must_use]
    pub fn from_parts(os: &str, arch: &str, abi: &str) -> Option<Self> {
        let os = HostOs::from_rust_os(os)?;
        let arch = HostArch::from_rust_arch(arch)?;
        let abi = TargetAbi::from_rust_abi(os, abi)?;
        Self::from_typed(os, arch, abi)
    }

    #[must_use]
    pub const fn os(self) -> HostOs {
        match self {
            Self::X86_64AppleDarwin | Self::Aarch64AppleDarwin => HostOs::Macos,
            Self::X86_64PcWindowsMsvc | Self::Aarch64PcWindowsMsvc => HostOs::Windows,
            Self::X86_64UnknownLinuxGnu
            | Self::Aarch64UnknownLinuxGnu
            | Self::X86_64UnknownLinuxMusl
            | Self::Aarch64UnknownLinuxMusl => HostOs::Linux,
        }
    }

    #[must_use]
    pub const fn arch(self) -> HostArch {
        match self {
            Self::X86_64AppleDarwin
            | Self::X86_64PcWindowsMsvc
            | Self::X86_64UnknownLinuxGnu
            | Self::X86_64UnknownLinuxMusl => HostArch::X86_64,
            Self::Aarch64AppleDarwin
            | Self::Aarch64PcWindowsMsvc
            | Self::Aarch64UnknownLinuxGnu
            | Self::Aarch64UnknownLinuxMusl => HostArch::Aarch64,
        }
    }

    /// Canonical Rust target triple spelling.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::X86_64AppleDarwin => "x86_64-apple-darwin",
            Self::Aarch64AppleDarwin => "aarch64-apple-darwin",
            Self::X86_64PcWindowsMsvc => "x86_64-pc-windows-msvc",
            Self::Aarch64PcWindowsMsvc => "aarch64-pc-windows-msvc",
            Self::X86_64UnknownLinuxGnu => "x86_64-unknown-linux-gnu",
            Self::Aarch64UnknownLinuxGnu => "aarch64-unknown-linux-gnu",
            Self::X86_64UnknownLinuxMusl => "x86_64-unknown-linux-musl",
            Self::Aarch64UnknownLinuxMusl => "aarch64-unknown-linux-musl",
        }
    }

    /// Short `<arch>-<os>` display label (e.g. `x86_64-linux`, `aarch64-macos`).
    #[must_use]
    pub fn short_host_tag(self) -> String {
        format!("{}-{}", self.arch(), self.os())
    }
}

impl fmt::Display for TargetTriple {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl FromStr for TargetTriple {
    type Err = String;

    fn from_str(s: &str) -> Result<Self, Self::Err> {
        match s {
            "x86_64-apple-darwin" => Ok(Self::X86_64AppleDarwin),
            "aarch64-apple-darwin" => Ok(Self::Aarch64AppleDarwin),
            "x86_64-pc-windows-msvc" => Ok(Self::X86_64PcWindowsMsvc),
            "aarch64-pc-windows-msvc" => Ok(Self::Aarch64PcWindowsMsvc),
            "x86_64-unknown-linux-gnu" => Ok(Self::X86_64UnknownLinuxGnu),
            "aarch64-unknown-linux-gnu" => Ok(Self::Aarch64UnknownLinuxGnu),
            "x86_64-unknown-linux-musl" => Ok(Self::X86_64UnknownLinuxMusl),
            "aarch64-unknown-linux-musl" => Ok(Self::Aarch64UnknownLinuxMusl),
            other => Err(format!("unsupported target triple: {other}")),
        }
    }
}

/// Short `<arch>-<os>` tag for the current build target, falling back to
/// `std::env::consts` only on unrecognized exotic targets.
#[must_use]
pub fn current_host_tag() -> String {
    match TargetTriple::current() {
        Some(triple) => triple.short_host_tag(),
        None => format!("{}-{}", std::env::consts::ARCH, std::env::consts::OS),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn roundtrip_all_supported_triples() {
        for triple in [
            TargetTriple::X86_64AppleDarwin,
            TargetTriple::Aarch64AppleDarwin,
            TargetTriple::X86_64PcWindowsMsvc,
            TargetTriple::Aarch64PcWindowsMsvc,
            TargetTriple::X86_64UnknownLinuxGnu,
            TargetTriple::Aarch64UnknownLinuxGnu,
            TargetTriple::X86_64UnknownLinuxMusl,
            TargetTriple::Aarch64UnknownLinuxMusl,
        ] {
            let parsed: TargetTriple = triple.as_str().parse().unwrap();
            assert_eq!(parsed, triple);
            let json = serde_json::to_string(&triple).unwrap();
            let decoded: TargetTriple = serde_json::from_str(&json).unwrap();
            assert_eq!(decoded, triple);
        }
        assert!(TargetTriple::current().is_some());
    }
}
