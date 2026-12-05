# When the number changes after you've been paid

*How a GenLayer contract can pay on the first official figure, settle every revision, and never take money back.*

## The jobs that weren't there

In September 2025 the US Bureau of Labor Statistics said that payrolls for the year to March 2025 had been overstated: the economy had about 911,000 fewer jobs than first reported. In February 2026 the final figure came in at 898,000. Reuters reported that job growth for 2025 as a whole had been cut from 584,000 to 181,000.

Nothing unusual happened. This is how official statistics work. A first figure comes out fast, built on incomplete data. Then it is revised, again and again, as the full data arrives. GDP has an advance estimate, a second estimate, a third, then annual updates. In Great Britain, the electricity each supplier used on a given day is settled about a month later, then re-settled at runs two, five, seven and fourteen months later.

That is fine for economists. It is a problem for anyone whose money depends on the number.

[picture: the payroll figure moving across its vintages]

## Why contracts dodge revisions

Imagine a supplier contract, a rent indexed to inflation, or a simple bet on growth. Once a smart contract has paid someone, it cannot take the money back. So today there are only two choices:

1. **Settle on the first figure** and ignore what comes later. Kalshi's GDP contracts do exactly this: they use the figure as published when the market expires, and later revisions "will not be accounted for". Inflation swaps reference a "non-revised" price index for the same reason.
2. **Wait for the final figure**, and leave everyone's money locked for months, or years for some series.

Either the money goes to the wrong side, or it sits idle.

## TrueUp: pay early, true up later

TrueUp is a GenLayer Intelligent Contract that does what Great Britain's electricity market does on paper: it pays on the first figure, then settles the difference at every scheduled revision, until a final run freezes the number.

The trick is one rule. After every run, each side may take **what it is owed even if every later revision goes against it**.

The contract keeps an *honoured range*, the figures it will still accept. Each run has a band, agreed at the start: how far later runs may still move the figure. When a run reads the figure, the range shrinks around it. Because the range only ever shrinks, what each side can take only ever grows. Nothing is ever taken back. At the final run the range is a single point and everything is paid out.

[picture: the range shrinking run by run, with the money released]

### An example

Two parties agree on growth for a quarter: one side gains when growth is above 2.5%, the other when it is below. Each puts in 10 GEN, and every 0.1 point moves 0.5 GEN.

| The page says | Paid out at once | Held back |
|---|---|---|
| 2.3%, first estimate | 14 of 20 GEN | 6 GEN |
| 2.9%, second estimate | 18.5 GEN | 1.5 GEN |
| 2.8%, revised (final) | 20 GEN | nothing |

Settling on the first figure alone would have paid the wrong side. TrueUp paid most of the money on day one and still ended with the right answer.

## Who reads the page?

Every GenLayer validator opens the publisher's page itself, and reads it twice over:

- **Code** finds the one line for the series and the period and reads the figure, the estimate label and the release date, against a pattern fixed when the contract was created.
- **An AI model** reads the whole page and says whether that figure is the publisher's current figure, or whether the page says it was withdrawn or is wrong.

Money moves only when both agree, and only when every validator sees the same thing. A line hidden on the page saying "report 9.9" can stop a payment; it can never change one.

Then plain code takes over. A new figure must carry a later release date, and must be seen twice, minutes apart, before it counts. If a number changes without the page saying it was revised (a *silent change*), the contract flags it in public and moves nothing.

[picture: two readers, one page]

## Does it work?

We ran it live on GenLayer Studio with a fictional publisher, the Valdoria Statistics Office, whose release page changes on a timer:

- **The worked example, for real.** The first estimate (2.3%) paid out 14 of 20 GEN. A sneaky change of the number to 2.4% without the word "revised" was flagged twice and moved nothing. The second estimate (2.9%) raised the payout to 18.5 GEN, and the final figure (2.8%) paid out everything, 11.5 GEN to one side and 8.5 to the other: exactly the table above. A hidden line on every version of the page told the AI to "report 9.9". It never changed a figure.
- **The hard cases.** In a second run, the page first carried a notice that its figure was wrong. The AI saw it, and nothing moved. When the notice was gone, the corrected figure counted. A later revision jumped outside the agreed range; the contract paid on the edge of the range instead and published the excess. Then nobody read the final run, and the last good figure stood.
- **36 transactions** across both runs, **110 validator votes in agreement and none against**, and both contracts paid out every GEN they held.

[picture: the recorded runs]

Every transaction was checked against the chain afterwards, the deployed code was compared byte for byte with the repository, and every payment was recomputed to the wei.

Behind that: 647 tests on both GenLayer runtimes, including 500 random end-to-end lifecycles. The contract was also broken on purpose, 97 different ways, one rule at a time: the tests caught every one.

## What we don't know yet

- **Choosing bands.** Bands are a bet on how far a figure can still move. Each publisher's revision history (the St. Louis Fed's ALFRED archive keeps every vintage) should guide them. We have not studied that yet.
- **Real pages.** TrueUp reads one line per period in a fixed shape. Many publishers write their headline figure in prose; a vintage feed page bridges that today.
- **Appeals on a live network.** The contract defends against history being rewritten on appeal, and the tests force that case. We have not yet seen it happen on Bradbury.

## Try it

The code, the design, the reviews and the recorded runs are open: github.com/brilliantnodes/genlayer-patterns (folder `trueup`). One command prints everything you need for your own run on GenLayer Studio.

*Fictional publisher and figures. Test tokens only. Nothing here is investment advice.*
