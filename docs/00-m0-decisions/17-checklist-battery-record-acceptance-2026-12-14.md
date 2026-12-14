# Checklist acceptance for the battery record

Reviewer ruling, 14 December 2026. Scope: the checklist gate that requires a committed battery record, and nothing else.

Revision 2, 14 December 2026. Clause 4 now states that the manifest includes the record itself. Revision 1 described the diff in clause 2 as the record plus the files the record says it wrote, and required in clause 3 that the changed path set equal the manifest, which a literal reader would find contradictory because the record would be an extra path. The reading is that the manifest lists every path the commit writes, the record included. Nothing else changed.

The problem this settles. The battery record can only be committed after the battery runs, and committing it moves the tree. So a record whose measured tree equals the tree under test cannot exist on the tree under test, and the gate fails by construction on every fresh tree. Two of the three options raised earlier weaken the guarantee the gate exists for, and the third costs a run every time.

The ruling.

1. A tree passes when it carries a committed battery record whose measured tree equals the tree under test.
2. A tree also passes when the record's measured tree equals the tree of the tree under test's single parent, and the only paths that differ between those two trees are the record and the files the record says it wrote. The record is written by the battery, so its own commit necessarily moves the tree; this clause names that fact instead of excusing it.
3. The second clause is proved rather than asserted. The checker computes both trees from the commit graph, diffs them, and requires the changed path set to equal the record's own manifest exactly: no extra path, no missing path, no rename, and every file matching the hash the manifest records for it. A tree with more than one parent does not qualify. A record whose measured tree is a grandparent or any other ancestor does not qualify.
4. The manifest is the record's own list of every path the commit writes, including the record itself, and it is part of the record. A manifest that omits its own path fails, because the diff would then carry a path the manifest does not name and the comparison in clause 3 could never hold. A directory is not a path set, so an exception phrased over a directory would widen the moment something else was written there; a manifest cannot widen without the diff disagreeing with it.
5. The record states the tree it measured, the commit the battery ran on, the job and the run that produced it, and the battery's command and exit status. The checker verifies the measured tree against the commit graph rather than trusting the field, and a record missing any of those fields fails.
6. This clause applies to the battery record alone. The M3 scope receipt stays pinned to `37026ce` and does not acquire the exception by being committed near the record.

Why this is not a weakening. The guarantee the gate exists for is that the battery ran on this tree. Under clause 2 the battery ran on a tree that differs from this one by exactly the record and the evidence the record itself wrote: the code, the gates, the fixtures and the prompts are the same bytes in both trees, and the diff in clause 3 is what proves it. A tree that changed anything else does not qualify, and the failure names the paths that differ.

What it does not cover. It does not make the record's contents trustworthy; it establishes which tree the record measured and that nothing else moved with it. It does not apply to any other receipt or evidence file. And it does not change the pack rule that one run on one head is cited, since under clause 2 the run cited is the one that produced the record and the battery result inside it is about a tree that differs from that head by the record alone.
