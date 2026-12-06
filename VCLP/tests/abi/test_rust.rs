#[path = "../../sdk/rust/abi.rs"]
mod abi;

use abi::{Api, AppDescriptor, TaskEntry, Value};
use std::mem::{align_of, offset_of, size_of};
use std::process::Command;

fn main() {
    let binary = std::env::args_os().nth(1).expect("C/C++ reference binary");
    let output = Command::new(binary).arg("--layout").output().expect("run reference");
    assert!(output.status.success());
    let c_layout: Vec<usize> = std::str::from_utf8(&output.stdout)
        .unwrap()
        .split_whitespace()
        .map(|field| field.parse().unwrap())
        .collect();
    assert_eq!(
        c_layout,
        [
            size_of::<Value>(),
            align_of::<Value>(),
            offset_of!(Value, generation),
            size_of::<AppDescriptor>(),
            offset_of!(AppDescriptor, tasks),
            size_of::<Api>(),
            offset_of!(Api, publish),
            size_of::<TaskEntry>(),
        ]
    );
    assert_eq!(abi::guarded_hook(|| 0), 0);
    assert_eq!(abi::guarded_hook(|| panic!("reference panic")), abi::FAULT);
}
