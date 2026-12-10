//! Host reference declarations for ICD-01/02. Target layout still needs verification.

use std::ffi::c_void;
use std::panic::{catch_unwind, UnwindSafe};

pub type Status = i32;
pub type Handle = u32;
pub const FAULT: Status = -9;

#[repr(C)]
pub struct Context {
    _opaque: [u8; 0],
}

#[repr(C, align(8))]
pub struct Value {
    pub bits: u64,
    pub source_ns: u64,
    pub source_seq: u32,
    pub epoch: u32,
    pub quality: u8,
    pub kind: u8,
    pub reserved: u16,
    pub generation: u32,
}

pub type Hook = unsafe extern "C" fn(*mut Context) -> Status;

#[repr(C)]
pub struct TaskEntry {
    pub task_id: u32,
    pub step: Option<Hook>,
}

#[repr(C)]
pub struct AppDescriptor {
    pub size: u32,
    pub abi_major: u16,
    pub abi_minor: u16,
    pub app_uuid: [u8; 16],
    pub task_count: u32,
    pub tasks: *const TaskEntry,
    pub init: Option<Hook>,
    pub start: Option<Hook>,
    pub stop: Option<Hook>,
    pub shutdown: Option<Hook>,
}

#[repr(C)]
pub struct Api {
    pub size: u32,
    pub abi_major: u16,
    pub abi_minor: u16,
    pub read: Option<unsafe extern "C" fn(*mut Context, Handle, *mut Value) -> Status>,
    pub publish: Option<unsafe extern "C" fn(*mut Context, Handle, *const Value) -> Status>,
    pub param_read: Option<unsafe extern "C" fn(*mut Context, Handle, *mut c_void, u32) -> Status>,
    pub now_ns: Option<unsafe extern "C" fn(*mut Context) -> u64>,
    pub can_send: Option<unsafe extern "C" fn(*mut Context, *const c_void, u32) -> Status>,
    pub emit_event: Option<unsafe extern "C" fn(*mut Context, u32, *const c_void, u32) -> Status>,
    pub param_lookup: Option<unsafe extern "C" fn(*mut Context, Handle, f64, f64, u32, *mut f64) -> Status>,
    pub param_part: Option<unsafe extern "C" fn(*mut Context, Handle, u32, u32, u32, *mut c_void, u32) -> Status>,
    pub param_trace: Option<unsafe extern "C" fn(*mut Context, Handle, *const c_void, u32) -> Status>,
}

/// Invoke Rust hook code inside an extern-C adapter in the host unwind profile.
pub fn guarded_hook(hook: impl FnOnce() -> Status + UnwindSafe) -> Status {
    catch_unwind(hook).unwrap_or(FAULT)
}

extern "C" {
    pub fn vclp_get_api_v1(ctx: *mut Context) -> *const Api;
}
