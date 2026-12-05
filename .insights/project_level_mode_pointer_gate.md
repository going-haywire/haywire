# The level-mode gate (ADR 0060): its traps

The design: [ADR 0060](../docs/adr/0060-the-browser-projects-the-route.md) and its
amendments (one class stamp, cards gate negatively and panels positively, nested stamps
only tighten, gestures from the server's handler table, the parity test). The CSS and
`isGated` are in `haywire/ui/components/access_gate/access_gate.vue`, commented. The gate is
a second layer; the edit route is the refusal that counts (ADR 0055).

Traps:

1. **Unmarked card content is `edit`.** A hand-made control on a card is dead below `edit`
   until it is stamped (`stamp_requires`). Panels are the opposite: only stamped writers
   are gated.
2. **`.connection-pin` sets `pointer-events: all !important`**, so the gate needs
   `!important` too, or an unstamped pin (a ghost pin) stays live.
3. **`pointer-events` inherits.** An exempt root gets `auto` back through a
   zero-specificity `:where()`. Never re-enable with `* { auto !important }`: it overrides a
   disabled widget's own `none`. Key on `.ui-node-slot *`, not `[data-node-id]`: pins carry
   it, and the card root must keep input for a double-click Enter.
4. **`pointer-events` leaves keyboard focus alone.** A capture `focusin` listener blurs a
   gated target through `window.hwAccess.isGated`, and a focused card input is blurred when
   a mode drop gates it. Change the CSS and `isGated` together:
   `test_css_and_isGated_agree` fails when they diverge.
5. **A canvas refuses everything until told otherwise.** `canvas.vue` defaults `levelMode`
   to `view` and `gestureRequires` to `{}`, so a manager must push both at construction; a
   canvas built without a manager must call `set_gesture_requires` itself. An unknown event
   type is a `console.error` and refused.

A number widget briefly enters its edit state on focus before the blur in `view`; nothing
is written.
