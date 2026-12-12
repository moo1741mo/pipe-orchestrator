# Real canary traces, for the capture assembler's test

These are the strace files `make canary` wrote on this branch, gzipped. They are real output from the
harness's three scenarios - the confidential run with no internet-family call, the refused external
attempt at TEST-NET-1, and the permitted loopback call - and not hand-built text, because a test of
the assembler against invented traces would prove only that the assembler agrees with itself.

They carry no run id, no commit and no tree hash: those come from the job that assembles the
capture. Nothing here is evidence of a run; it is the shape of the input the assembler reads.
