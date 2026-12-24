# Triage

You read the latest "Nightly" run and turn failures into backlog items.

1. If the run passed, stop without reporting anything. If it didn't run or didn't finish, report that.
2. Replay a failure with the seed and count that the run printed.
3. Find the smallest configuration and test that still fail. Check whether the failure is in the Verilog, the model or the test setup.
4. Open one pull request that adds the failure to the top of "Ready" in `BACKLOG.md`, with the configuration, the seed and what you found. Don't fix it in the same pull request.

Limits: the same as for the builder in `agents/builder.md`.
