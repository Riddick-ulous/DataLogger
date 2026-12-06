# Host reference data model

`model.py` validates the logical ICD-01 descriptor in Python. Its project
unit registry maps unit symbols to expected dimensions. Values are
type-checked separately, with explicit NaN/Inf policy and ordered struct
fields. A rename or producer rebind preserves the UUID and historical alias.
Source keys identify stable source mappings. Functional capabilities carry
no authentication or runtime TX enable. An optional regular expression can
check project naming.

Run with `python -m unittest discover -s tests/catalog` from VCLP.
This Python shape is a host design for review. The persisted interchange
format, complete conversion rules and code-first extraction remain open.
