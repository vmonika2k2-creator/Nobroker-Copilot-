# Figma "claude redesign" audit (Norman principles) and what the code does about it

Screens covered: W1 entry, W2/W3 packages, Fix or service things, W4 questions, W5 processing, W6 result, W7 small jobs, W8 time and pay, WN3 best deal.

| Principle | Finding in Figma | Code |
|---|---|---|
| Gulf of evaluation | **WN3 shows "Best deal ₹5,479, save ₹666" and a plumbing check-up of ₹299.** The knowledge pack says there is no bundle or discount data and no plumbing price. | Multi-service shows the **sum of list prices** and "offers show in the app at checkout". Plumbing goes to a person. Confirm real data, then add it to `build_data.py`. |
| Gulf of evaluation | **W5 says "Checking technician visit times in Pune"**, but no availability data exists (pack gap 12). | Stage text changed to what is really done. Start time is labelled "preferred", confirmed after booking. |
| Conceptual model | **W8 asks home size (BHK)** for apartment tiers; the pack says apartment prices are flat per tier. | BHK asked only for Post-Interior pricing. |
| Signifiers | Mic icon has no label; stepper steps look clickable but are not. | Mic has an accessible name; stepper is a labelled progress list, with "Edit" links on answers. |
| Constraints | Free text can say anything on a screen that expects a choice. | Options are the only valid answers for a question; typed answers are matched to options, otherwise treated as a question. |
| Feedback | W7 "Add" gives no running total. | Live total and per-item quantity (`output` with aria-live). |
| Error recovery | Wrong answer means starting over. | Edit any answer; Back; Restart; session survives reload. |
| Slips | Phone and landmark errors appear only after submit. | Field-level messages with `aria-describedby`; nothing booked until paid in app. |
| Accessibility for homeowners | Small text, colour-only states. | A+ text size toggle, 44px targets, focus ring, skip link, live regions, reduced motion, tick/cross glyphs not colour alone, voice input. |
| Slip: durations | W7 shows durations (20 mins, 45 mins) not in the pack. | Not shown until sourced. |
| Geyser flow (W4) | Exists in Figma, no geyser prices in the pack. | Goes to a person. |
