from datalogger.pi import PI_DEVICE_ID, PI_DEVICE_ROLE, PI_METADATA_VERSION, iter_variables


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
