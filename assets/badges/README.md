# Deal tier pins

MJ designed and supplied these on 20 Dec 2026 as one sheet. They were cut into
four transparent PNGs here -- nothing was drawn, generated or altered beyond
removing the page background behind them.

| file | tier | threshold |
| --- | --- | --- |
| `black-friday-steals.png` | Black Friday Steals | 50% off and above |
| `gold-deals.png` | Gold Deals | 30-49% off |
| `black-friday-prices.png` | Black Friday Prices | 15-29% off |
| `todays-black-friday-deals.png` | Today's Black Friday Deals | added today |

A product only carries a pin when the discount is proved against a real
was-price from the merchant. No was-price, no pin -- never a tier worked out
from a number we invented.

## How the background was removed

Not by a brightness threshold. That punched black speckles through every
bright highlight on the gold, because a white glint on a gold rim is "light and
unsaturated" exactly like the page is. The cut uses a flood fill inward from
the edges instead, so only background actually reachable from outside the badge
is made transparent and an enclosed highlight survives.

Checked by compositing all four on the site's dark background before
committing, which is how both faults were caught.
