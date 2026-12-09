# Elsewhere criteria

A spec can span several repositories. The Spec reviewer lists each elsewhere criterion under
`elsewhere`: an AC-N the spec places in another repo, on its defining line before its id or in a
heading over it, under a name that is not this repo's.

The workflow refuses an entry the spec does not back that way, leaving the AC-N unmapped and the
axis failed. Accepted ones come back in `spec.elsewhere` and the Spec status. On the by-hand path,
apply the same rule yourself before you count an entry.

An accepted elsewhere criterion is not met by this review. The step 6 comment lists each with the
repo whose review covers it, or "not yet reviewed".

When the spec names no repo for criteria you know live elsewhere, fix the spec and review again
rather than ruling the findings away.
