# MJ's original designs — the source of truth

Six designs, handed over 22 Dec. Each took him hours. **These files are the
originals and nothing overwrites them.** Anything the site uses is derived
from these — cut out, resized, converted — and derived copies go elsewhere,
never back on top of these.

| file | what it is |
|---|---|
| `card-three-sizes.png` | The deal card at 320px (large), 240px (standard), 160px (compact) |
| `heart.png` | The save/favourite heart. Gold frame, rainbow gem fill, sparkle top-right |
| `price-drop-bell.png` | The price-drop alert bell. "PRICE DROP ALERTS" on the band, EBF seal, gold down-arrow with a $ |
| `coupon-badge.png` | The round coupon badge. Gold ticket on a rainbow swirl, "EBF / EVERYDAY BLACK FRIDAY" on the lower band |
| `coupon-copied-desktop.png` | "Coupon copied" pop-up for a computer — ends in `CTRL + V` |
| `coupon-copied-phone.png` | "Coupon copied" pop-up for a phone — clipboard icon and PASTE AT CHECKOUT, no keyboard keys |

He sent the coupon badge twice; the two files were byte-identical
(md5 9cbf98d3300219752537e0ad4d5d68bc), so one copy is kept.

## What he asked for, in his words

- "You have to actually use these stuff" — not a copy, not a redraw. The real
  artwork, cut out of its background and placed.
- The heart and the popup panels need **cutting out**: the heart off the white,
  the popup panel off the dark field, keeping the confetti and the rainbow
  swirl because they are part of the pop.
- The coupon chip only appears **when there really is a coupon**. Otherwise it
  stays hidden.
- Desktop gets the `CTRL + V` pop-up, phone gets PASTE AT CHECKOUT. The site
  decides which.

## Two things I flagged to him, unresolved

1. **The compact card is 160px wide.** On a phone the title and the
   crossed-out price get very small. Worth testing on a real phone before it
   goes everywhere.
2. **The heart has one state.** A save button needs two — before the tap and
   after. The second does not exist yet.
