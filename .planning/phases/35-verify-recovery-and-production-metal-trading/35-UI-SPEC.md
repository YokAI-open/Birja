# Phase 35 UI Verification Contract

Use Birja’s existing design system and the Phase 32, 33 and 34 UI contracts.
The release checks exercise the existing Metals, trade, Portfolios and History
screens in the built candidate and the serving release.

## Markets and ticket

- Navigate from the Metals tab to Gold (XAU), Silver (XAG) and Platinum (XPT).
  The qualified completed-day USD close, authored UTC date, troy-ounce unit
  and compact source credit match the underlying observation.
- Sign in and select the intended portfolio through the existing controls.
  For each metal, preview a fractional-ounce buy and sell, then confirm and
  read the receipt. Match quantity, execution price, signed USD amount, cash
  and position to the exact API strings and persisted fill.
- Exercise stale prices and repricing in the built CI stack. Confirm that the
  user can see why a trade needs a fresh preview and that a rejected
  confirmation leaves both cash and holdings intact. Keep duplicate
  confirmation tied to its original receipt.

## Portfolios and History

- Reconcile the selected portfolio’s cash, holdings and any eligible metal
  valuation. In History, use the Metals filter and normal details controls to
  account for all six fills and their original price evidence.
- Check privacy and portfolio switching in the isolated built stack. Confirm
  that an unrelated portfolio remains unchanged and that private activity
  stays scoped to the selected portfolio.
- Reuse the Phase 33 and 34 desktop, mobile, keyboard and zoom evidence where
  the rendering inputs still match. If release work changes visible behavior,
  recheck the affected paths and viewport or accessibility behavior. Serving
  evidence uses the signed-in flow and sanitized results with secrets and
  private activity kept in the approved storage.

## References

- `design-system/birja/MASTER.md` and `design-system/birja/pages/markets.md`
- Phase 32 source and discovery verification
- `.planning/phases/33-trade-precious-metals-in-existing-portfolios/33-UI-SPEC.md`
- `.planning/phases/34-reconcile-metal-holdings-and-history/34-UI-SPEC.md`
