# Third-party inventory

There are currently no vendored or directly linked third-party product components.
WP3.04 evaluates asammdf 8.8.35 (LGPL-3.0-or-later) as an isolated host
writer candidate and mdfreader 4.8.1 (GPL-3.0-or-later) as an independent,
test-only reader. Their complete Python environment is pinned in
`ci/mdf-poc-requirements.txt`; neither library is copied into this repository.
WP3.08 evaluates XCPlite at commit `52c3d13f96a64a144e66cdb567e86cfa95dbfb32`
under its MIT license. It was built and tested separately; no XCPlite code
or binary is currently part of the VCLP product.
The host build uses CMake (BSD-3-Clause), Ninja (Apache-2.0), CPython
(Python-2.0), and the platform compiler and runtime. These are development tools
and prerequisites. Their versions appear in the host evidence report. Product
distribution, including system runtime linkage, needs a separate license review
and a release SBOM.
