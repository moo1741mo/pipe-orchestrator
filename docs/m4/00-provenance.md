# M4 source provenance

Every M4 source document, its origin and its bytes. Recorded so a reader can check a
document without trusting this file: the hash is of the committed file.

| File | Origin | Lines | Bytes | SHA-256 |
| --- | --- | --- | --- | --- |
| `docs/m4/01-gate-definitions.md` | reviewer-issued v1.3, supersedes v1.0 and v1.2 entirely | 215 | 25,501 | `0bac066079318d4b940eca2ba439995c2a0feed22622af29f0f11e0ac5dcfc67` |
| `docs/m4/03-appendix-c-checklist.md` | `docs/reference/pipeline-build-plan.txt` lines 3244-3459 at `37026ce`, ending where Appendix D begins at 3460 | 216 | 9,513 | `46e8d75dae6c77cf500e5ae14cac329741c29f99490d6252b2f775913f95183a` |
| `docs/m4/04-appendix-d-known-mistakes.md` | `docs/reference/pipeline-build-plan.txt` lines 3460-3496 at `37026ce`, ending where Appendix E begins at 3497 | 37 | 4,274 | `a9958657c3a220dba3114c05016b967c0fe18c86b25e9e99318a7442d4eaa831` |

Appendix A (lines 1354-1477, 124 lines, 5,134 bytes, SHA-256
`3190f244a36797245c7eae1d1aba1d7dd82c30a50ae855ef20b955b93d2f8ce6`) is not duplicated here:
v1.3 cites it by hash and it is delivered as an attachment, so a copy in the tree would be a
second record that could drift from the first.

## Known defect in v1.3, preserved rather than edited

v1.3 contradicts itself on Appendix C and D. The receipts section says they are committed as M4
artifacts with their source line range and hash; the closing "Appendix A, read" paragraph still
carries the v1.2 sentence that they are inputs rather than M4 deliverables and belong in the M4
bundle as referenced material. The parent ruled that the receipts section governs, and corrected
bytes are requested from the reviewer. These files are committed verbatim; the contradiction is
recorded here rather than fixed by editing a document the reviewer owns.
