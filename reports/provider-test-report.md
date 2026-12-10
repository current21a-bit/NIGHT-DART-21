# Provider test report

**Status: not live-verified.** No OpenAI or Gemini secrets were supplied to the build environment, so no authenticated provider request or generation was attempted.

The application has server-side health-check code for OpenAI's model-list endpoint and Gemini's model-list endpoint. It does not expose keys to the browser or log response bodies. Those checks only establish model-list API access; they do not prove available credits, free quota, model suitability, or media-generation capability. Provider generation and paid fallback are disabled.

Current official reference pages requested during this build: OpenAI Models API (`https://platform.openai.com/docs/api-reference/models/list`) and Gemini Models API (`https://ai.google.dev/api/models`). Both documentation fetches failed because DNS/network resolution was unavailable in the build environment. The endpoint paths therefore remain unverified against the latest live docs, and no secret-bearing request was attempted.

Enter secrets only in the deployment secret manager, then inspect Settings. No secret needs to be included in this archive.
