# Sample Data

This folder hosts fixtures used by the test suite and the Streamlit demo.

## What's generated

`generate_sample_data.py` writes:

- `sample_candidates.xlsx` - 3 fake candidates with `candidate_id`, `candidate_name`,
  and a couple of optional columns.

## What you provide

For end-to-end runs you'll also want a `documents/` subfolder with example
files for each `config.DOCUMENT_TYPES` entry. None of these are checked in
because they typically contain PII.

Suggested layout:

```
tests/sample_data/
  sample_candidates.xlsx           (generated)
  documents/
    candidate_001/
      aadhaar.pdf
      pan.jpg
      degree.pdf
    candidate_002/
      ...
```

## Regenerating

```bash
python tests/sample_data/generate_sample_data.py
```

The script is deterministic (seeded), so re-running reproduces the same
candidate roster.
