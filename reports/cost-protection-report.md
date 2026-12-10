# Cost protection report

**Status: PASS for implemented local workflow.**

- Default `MAX_PROJECT_SPEND_USD` is `0`.
- All created jobs record estimated and actual provider spend as `$0.00`, with paid-provider consent false.
- Production is a local FFmpeg process; no generation endpoint is called.
- Provider health checks list available models only and are not a production action.
- There is no user-triggered paid generation path in this build. Configuring a positive spend ceiling does not enable one.
- Hosting, storage, and network infrastructure can still incur charges based on the deployment provider.
