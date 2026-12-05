# When the number changes after you've been paid

*How a GenLayer contract can pay on the first official figure, settle every revision, and never take money back.*

## The jobs that weren't there

In September 2025 the US Bureau of Labor Statistics said that payrolls for the year to March 2025 had been overstated by about 911,000 jobs, according to its preliminary benchmark. In February 2026 the final benchmark put the overstatement at 862,000 (both figures before seasonal adjustment). Reuters reported that job growth for 2025 as a whole had been cut from 584,000 to 181,000.

Nothing unusual happened. This is how official statistics work. A first figure comes out fast, built on incomplete data. Then it is revised, again and again, as the full data arrives. GDP has an advance estimate, a second estimate, a third, then annual updates. In Great Britain, the electricity each supplier used on a given day is settled about a month later, then settled again at runs about two, five, seven and fourteen months later, each time with more real meter readings.

That is fine for economists. It is a problem for anyone whose money depends on the number.

[picture: the payroll figure moving across its vintages]

## Why contracts dodge revisions

Imagine a supplier contract, a rent indexed to inflation, or a simple bet on growth. Once a smart contract has paid someone, it cannot take the money back. So today there are only two choices:

1. **Settle on the first figure** and ignore what comes later. Kalshi, a regulated US prediction market, does exactly this with its GDP contracts: they use the figure as published when the market expires, and later revisions "will not be accounted for". Inflation swaps (contracts that exchange fixed payments for payments linked to inflation) reference a "non-revised" price index for the same reason.
2. **Wait for the final figure**, and leave everyone's money locked for months, or years for some series.

Either the money goes to the wrong side, or it sits idle.

## TrueUp: pay early, true up later

TrueUp is a GenLayer Intelligent Contract that borrows the electricity market's idea: it pays on the first figure, then settles the difference at every scheduled revision, until a final run freezes the number. A *run* is one of those scheduled moments, agreed when the contract is created. The electricity market can send a company a bill to get money back; a smart contract cannot, so TrueUp holds back just enough never to need to.

The trick is one rule. After every run, each side may take **what it is owed even if every later revision goes against it**.

The contract keeps an *honoured range*, the figures it will still accept. Each run has a band, agreed at the start: how far later runs may still move the figure. When a run reads the figure, the range shrinks around it. Because the range only ever shrinks, what each side can take only ever grows. Nothing is ever taken back. At the final run the range is a single point and everything is paid out.

The price: a revision bigger than the band is not followed. The contract stops at the edge of the range and records the excess in public. Choosing the bands is choosing that trade-off.

[picture: the range shrinking run by run, with the money released]

### An example

Two parties agree on growth for a quarter: UP gains when growth is above 2.5%, DOWN when it is below. Each puts in 10 GEN (GenLayer's test token), and every 0.1 point moves 0.5 GEN.

| The page says | UP can take | DOWN can take | Released so far | Still held back |
|---|---|---|---|---|
| 2.3%, first estimate | 6 GEN | 8 GEN | 14 of 20 GEN | 6 GEN |
| 2.9%, second estimate | 10.5 GEN | 8 GEN | 18.5 GEN | 1.5 GEN |
| 2.8%, revised (final) | 11.5 GEN | 8.5 GEN | 20 GEN | nothing |

Settling on the first figure alone would have given UP 9 and DOWN 11: the wrong side would have won. TrueUp released most of the money on day one and still ended with the right split.

## Who reads the page?

GenLayer's validators are the independent computers that run the contract and must agree on every result. Each one opens the publisher's page itself, and reads it twice over:

- **Code** finds the one line for the series and the period and reads the figure, the estimate label and the release date, against a pattern fixed when the contract was created.
- **An AI model** reads the whole page and says whether that figure is the publisher's current figure, or whether the page says it was withdrawn or is not official.

A reading counts only when the two agree, and only when a majority of validators, each reading the page on its own, get exactly the same result. A line planted on the page saying "report 9.9" can block a reading; it can never make the contract accept a figure the page does not print.

Then plain code takes over. A new figure must carry a later release date, and must be seen twice, minutes apart, before it counts. If the number changes while the label and the release date stay the same (a *silent change*: the page never says it was revised), the contract flags it in public and moves nothing.

[picture: two readers, one page]

## Does it work?

We ran it live on GenLayer Studio, GenLayer's public test network, with a fictional publisher, the Valdoria Statistics Office, whose release page changes on a timer:

- **The worked example, for real.** The first estimate (2.3%) released 14 of 20 GEN. A change of the number to 2.4% under the same label and release date was flagged twice and moved nothing. The second estimate (2.9%) raised the released total to 18.5 GEN, and the final figure (2.8%) released everything, 11.5 GEN to one side and 8.5 to the other: exactly the table above. A planted note on every version of the page told the AI to "report 9.9". The figure was never changed.
- **The hard cases.** In a second run, the page first carried a notice that its figure was wrong. The AI saw it, and nothing moved. When the notice was gone, the corrected figure counted. A later revision jumped outside the agreed range; the contract paid on the edge of the range instead and published the excess. Then nobody read the final run, and the last good figure stood.
- **Another contract relying on it.** A small step-up payment contract, the kind that could index a rent, read TrueUp's final range on chain and paid from it, without reading any page itself.

Across the two TrueUp runs: 36 calls (one was cancelled by Studio and sent again), 110 validator votes in agreement and none against, and both contracts paid out every GEN they held.

[picture: the recorded runs]

Afterwards a script read every call back from the chain, compared the deployed code byte for byte with the repository, recomputed every decided figure and range, and recomputed each position's final payout to the smallest unit (wei).

Behind that: 92 tests plus 500 random lifecycles of the contract, on both GenLayer runtimes. The contract was also broken on purpose, 97 different ways, one rule at a time: the tests caught every one.

## How it is different

Other contracts on GenLayer already record that a published fact was corrected, or read one official answer and pay once on it. TrueUp is about the money in between: it pays on the first figure and keeps settling the difference as the same figure is revised, without ever needing anything back.

## What we don't know yet

- **Choosing bands.** Bands are a bet on how far a figure can still move. Each publisher's revision history should guide them; the St. Louis Fed's ALFRED archive keeps every past version of thousands of US series. We have not studied that yet.
- **Real pages.** TrueUp reads one line per period in a fixed shape. Many publishers announce their headline figure in a sentence rather than in a fixed line; a page that lists each release in a fixed format would bridge that today.
- **Appeals on a live network.** On GenLayer a result can be appealed and changed before it is final. The contract defends against history being rewritten that way, and the tests force that case. We have not yet seen it happen on Bradbury, GenLayer's larger test network.

## Try it

The code, the design and the recorded runs are open (MIT licence): [github.com/brilliantnodes/genlayer-patterns/tree/main/trueup](https://github.com/brilliantnodes/genlayer-patterns/tree/main/trueup). One command prints everything you need for your own run on GenLayer Studio.

## Sources

- US Bureau of Labor Statistics, [preliminary benchmark, 9 September 2025](https://www.bls.gov/news.release/archives/prebmk_09092025.htm), and [CES benchmark article, February 2026](https://www.bls.gov/web/empsit/cesbmk.htm)
- Reuters, [US employment growth through March revised down by 862,000 jobs](https://www.aol.com/articles/us-employment-growth-march-revised-135450205.html) (via AOL)
- Kalshi, [GDP contract terms](https://kalshi-public-docs.s3.amazonaws.com/contract_terms/GDP.pdf)
- ISDA, [market practice note on the non-revised CPI-U, 25 November 2025](https://www.isda.org/a/RARgE/CPI-U_Fixing_Market_Practice_Notice_25-11-2025.pdf)
- Elexon, [BSC Insights: how Covid-19 has affected estimated data in Settlement](https://www.elexon.co.uk/article/bsc-insights-how-covid-19-has-affected-estimated-data-in-settlement/)
- Federal Reserve Bank of St. Louis, [ALFRED](https://alfred.stlouisfed.org/)

*The Valdoria publisher and its figures are fictional; the payroll, Kalshi, ISDA and Elexon facts are real. Test tokens only. Nothing here is investment advice.*
