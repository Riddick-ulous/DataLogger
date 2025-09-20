from dataclasses import dataclass

from datalogger.pi import (
    PI_DEVICE_ID,
    PI_DEVICE_ROLE,
    PI_METADATA_VERSION,
    get_registry,
    iter_variables,
    register_variable_name,
    register_variable_ref,
    unregister_variable,
)


def test_pi_registry_variables() -> None:
    variables = list(iter_variables())
    assert len(variables) >= 3
    identifiers = {var.identifier for var in variables}
    assert "pi.cpu_load" in identifiers
    first = variables[0]
    assert first.source_device == PI_DEVICE_ID
    assert first.path is not None
    assert first.category in {None, "system", "logging"}


def test_pi_metadata_constants() -> None:
    assert PI_DEVICE_ID == "raspberry-pi"
    assert PI_DEVICE_ROLE == "pi"
    assert isinstance(PI_METADATA_VERSION, str)


@dataclass
class _State:
    value: int = 5


def test_register_variable_ref_object() -> None:
    state = _State()
    runtime_var = register_variable_ref(
        state,
        "value",
        identifier="pi.test.state",
        rate_hz=None,
        writable=True,
        category="test",
        description="State value for testing",
        replace=True,
    )
    descriptor = runtime_var.descriptor
    assert isinstance(descriptor.numeric_id, int)
    assert descriptor.rate_hz == 0
    assert descriptor.storage_bytes in {1, 2, 4, 8}
    assert runtime_var.read() == 5
    assert runtime_var.write is not None
    runtime_var.write(12)
    assert state.value == 12
    unregister_variable("pi.test.state")


def test_register_variable_ref_mapping() -> None:
    data = {"value": 7}
    runtime_var = register_variable_ref(
        data,
        "value",
        identifier="pi.test.map",
    )
    descriptor = runtime_var.descriptor
    assert descriptor.storage_bytes == 1
    assert descriptor.rate_hz == 0
    assert runtime_var.read() == 7
    unregister_variable("pi.test.map")



def test_register_variable_name_helper() -> None:
    state = {"sum_value": 10}
    runtime_var = register_variable_name(
        "sum_value",
        namespace=state,
        identifier="pi.test.sum",
        writable=True,
    )
    assert runtime_var.read() == 10
    assert runtime_var.descriptor.storage_bytes == 1
    assert runtime_var.write is not None
    runtime_var.write(15)
    assert state["sum_value"] == 15
    unregister_variable("pi.test.sum")
