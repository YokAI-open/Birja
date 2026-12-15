---
status: complete
---

# Birja 1.0.0 release preparation

The release branch integrates the current production fixes through
`dcbe6ad0` and the current development branch at `b8471ff6`. The release
metadata, README, screenshots and notes are in `4eae2ca7`.

The production frontend build, lint and
package formatting passed. All 1,539 frontend tests passed. The compiler
produced index, JavaScript and CSS assets identical to the serving build.
Chromium captured Markets, Trade, Portfolios and History from that compiled
application with synthetic data and no outside network requests. Local
links, PNG dimensions, both lockfiles and Compose configuration passed.

Publication and required GitHub CI are pending. Previous releases and
milestone tags remain available.
