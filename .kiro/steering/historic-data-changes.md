# Changes that affect data already in the catalogue

The catalogue is built title by title as titles are retrieved (requested, resolved, placed, tagged, scored). A change
to the rules that produce that data does not reach titles already stored: they keep the answers they were given.

When a requested change would alter data or ratings already in the catalogue — matching or placing rules, tagging
and genre rules, ratings, renown, copy confidence checks or levels, what a title or copy stores, or the meaning of
an existing field — then before or alongside making the change:

1. **Warn.** Say plainly that the change affects historic data, which data (fields, titles, kinds), and roughly how
   much of the catalogue, from a read of the database where that can be done without the network.
2. **Draft a targeted corrections proposal.** Not a blanket re-run. It names:
   - which titles or copies are affected, and how they're picked out (a query, or a re-feedable list for
     `tag <list>` / `request --source recheck`);
   - what would change for them, with a before/after sample;
   - what it costs (network calls, run time) and what can be done from stored data alone;
   - what is irreversible (anything dropped), and how it can be undone or checked afterwards.
3. **Wait for the go-ahead** before running the correction. The rule change itself may go ahead; the correction to
   stored data is a separate, confirmed step.

New data retrieved after the change gets the new rules automatically; that needs no proposal.
