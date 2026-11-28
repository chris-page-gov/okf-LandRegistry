# Land Registry 0.4.0 release lane

This lane stages an independent metadata-discovery candidate using OKF Core
0.3 Markdown. It includes no new source acquisition, property records or
legal determinations. The frozen 0.3.0 source, runtime and release evidence
remain in their existing paths.

Core source, canonical typed assertions and the Reader projection have
separate digest bindings. The source preserves 10,951 identities and 22,267
typed assertions from the frozen semantic graph. The versioned Reader adds
complete display labels for all 10,951 governed routes, including the GOV.UK
and HM Land Registry rights endpoint. Catalogue records use their linked
primary topic’s frozen title. The data manifest and descriptor bind the index.
The change leaves the assertion endpoints, evidence, rights and observation
times unchanged. The retained semantic serialisations still use Core 0.2
and Bundle Wiki v1.

## Verify and build

Use a clean checkout of this versioned lane, a separate worktree at the
predecessor recorded in [lane.json](lane.json), the hash-locked CPython
3.12.11 environment and the exact Explorer consumer in
[the consumer lock](../../contracts/okf-explorer.consumer-lock.json).

Run `bash release/v0.4.0/build_lane.sh FROZEN_CHECKOUT EMPTY_OUTPUT PYTHON`
into two separate directories. This derives the Core 0.3 source and copies
the governed metadata offline. The second build must match the first and the
frozen candidate committed under this lane. The dedicated Actions check
rebuilds and rehashes the candidate. It has read-only repository access.

Run the governed Stage 1 and snapshot checks in `technical_gates.py`,
then the exact pinned Explorer product and calibration invocations with the
generated journey definitions. Use `site_browser.mjs` for the four
authored routes and their keyboard, reflow and browser-quality checks.
Obtain a separate exact-candidate rights, evaluation and release review.
Use `verify_and_package.py` to compare both builds, all graph objects,
the label binding and the two ZIP archives. Use `package_metadata.py`
to create provenance and SPDX evidence for the exact archive.
The independent review must cover the gate definitions in
[release assurance](../../docs/release-assurance.md). Retain failing results
and dispositions. A hard failure keeps the candidate out of owner review.

## Owner decision and publication

Store G1–G8 receipts and independent review outside the candidate commit.
`review_lane.py assemble` rehashes them and creates the exact evidence
manifest. Use the approved review procedure to authenticate the owner.
`verify-owner-decision` checks scope, evidence and chronology for the
versioned decision. It cannot authenticate the person who submitted it.
The lane deliberately disables automatic publication.

Once the owner approves and separately authorises publication, verify the
archive and route against their bound evidence. Stage the candidate under
the planned versioned Pages path in [lane.json](lane.json). Preserve the
current 0.3.0 site. Verify public bytes, source and Reader journeys before
confirming promotion. Keep the exact owner decision and later publication
evidence separate from the candidate and from its G1–G8 receipts.
