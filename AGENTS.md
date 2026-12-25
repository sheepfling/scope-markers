# Python engineering policy

## Structured return values

Document structured returns in the docstring of every public function, method and private helper.
Explain what callers receive in domain terms. Repeating the annotation is insufficient.

- For mappings, describe what each key identifies and what its value represents. Explain missing keys
  and empty results when callers need to distinguish them.
- For collections, describe the elements and any guarantees about order, duplicates or uniqueness.
  State units, index origins and the meanings of sentinel values where applicable.
- Prefer a `NamedTuple` when a fixed tuple has distinct fields and callers rely on unpacking.
  For positional contracts, document each position in order. Preserve existing public contracts.

During review, check that a caller can interpret the result without reading the implementation.
The pytest check in `tests/test_return_docs.py` catches missing docstrings on common collection returns.
Reviewers check the meaning of the prose and any return types the check does not recognize.

For example, describe a `dict[str, set[int]]` of markers as mapping each standalone marker string to the
zero-based physical line indices where it occurs. A value of `{0, 3}` identifies the first and fourth lines.
