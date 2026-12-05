# Choose your model provider

Dot is the default, not a requirement. Choose a provider during setup or open Settings → General → Provider. Your conversation, files and approval controls stay in Companion when you change providers. Inference goes to the endpoint you select.

| Connection | Setup | Protocol |
| --- | --- | --- |
| Dot | Enter your Dot API key and choose a model. | Chat Completions with Dot session handling |
| Ollama | Start your local Ollama server, choose Ollama, then Find models. No Dot account or key is needed. | Native `/api/chat`, streamed NDJSON |
| LM Studio | Start its local server, choose LM Studio and Find models. Enter a key if your server requires one. | Compatible `/v1/chat/completions` |
| OpenRouter | Enter your own OpenRouter key and choose a model. | Compatible Chat Completions |
| Anthropic | Enter your Anthropic API key, then Find models or enter its ID. | Native Messages, streamed SSE |
| Google Gemini | Enter your Gemini API key, then Find models. | Native GenerateContent, streamed SSE |
| Responses API | Enter a key for the configured Responses endpoint. | Native Responses, streamed SSE |
| Other provider | Enter a compatible server URL, API key if required, and model ID. Find models is optional. | Chat Completions, Ollama, Messages, GenerateContent or Responses |

For Ollama, use `http://127.0.0.1:11434`, without `/v1`. Install a model in Ollama first. Companion lists installed models; it never downloads one automatically. The adapter checks advertised tool and vision capabilities before inference, retains tool results and images across turns, and streams text and thinking separately. A smaller local model may be slower or less reliable at agent tasks than a hosted model.

For LM Studio, the default is `http://127.0.0.1:1234/v1`. Other compatible servers, including vLLM and llama.cpp, can use Other provider. Compatibility is determined by the protocol and selected model, not the provider's name. Native Messages, GenerateContent and Responses endpoints have dedicated adapters. Select the matching API format under Other provider for a custom gateway. Protocol support does not imply support for every model, server-side tool or vendor-specific extension.

Local loopback endpoints can omit authentication. Remote endpoints require HTTPS and a key, including remote Ollama. Plain HTTP LAN servers are not supported. Changing the endpoint or protocol clears the previous credential, and requires a model selection. Enter the new provider's key explicitly. Switching back does not restore an old key automatically. Finish or cancel pending tasks before changing the connection; Companion never reroutes active work silently.

Find models only requests the catalog. It does not save the draft or run inference. If a provider does not expose a catalog, enter the model ID manually. Continuing onboarding sends the greeting to your selected model. Hosted inference may consume credits.

A saved configuration is not proof of connectivity. Connections shows Not tested until you intentionally run Test. Checks show Checking, Connected or Needs attention, with the last check time. Changing the key, model, protocol or endpoint invalidates that result. A successful text check does not prove tool or image quality.

## Tools and privacy

Computer use, files, browser controls, memory, schedules and approvals belong to Companion, not the inference provider. Tools still need their own permissions and prerequisites. Visual computer tasks require a model that supports images and tool calls.

Dot's integrated web search is available on the Dot route. With other model providers, configure Brave Search or SearXNG for web search. Direct page fetching, browser tools and Commons image search are separate tools. Selecting Ollama does not make enabled web, Telegram or Gmail connections offline. With a hosted model, conversation context and requested screenshots are sent to that provider. Local model inference alone does not guarantee every enabled feature stays on-device.

## Failures

| Failure | What to do |
| --- | --- |
| Authentication | Check or replace your provider key. |
| Credits | Fund the account for your selected provider. Dot credits do not pay another provider. |
| Rate limit | Wait and retry. Only explicit pre-stream 429 responses are retried, up to three attempts with bounded delays. |
| Context limit | Compact the conversation or explicitly select a suitable model. |
| Interrupted stream | Review the task before resuming. Partial streams are not automatically replayed. |
| Missing local server | Start Ollama or LM Studio and check the URL. |
| Unsupported tools or vision | Select an installed model that supports the required capabilities. |

Context metadata is used when available, with a conservative fallback. Ollama receives an explicit bounded context setting. No automatic provider fallback is enabled.

## Native API connections

Use `https://api.anthropic.com/v1` for Messages, `https://generativelanguage.googleapis.com/v1beta` for Gemini, or your Responses API base URL ending in `/v1`. Enter a model ID available to your account. Companion does not substitute a different model when one fails.

The native transports send images and tool results in each API's format and stream text separately from available reasoning summaries. Signature-bearing reasoning and tool parts stay in local conversation history and are returned only to the same endpoint, protocol and model. This preserves multi-turn tool use without replaying another provider's opaque metadata. Responses uses `store: false` and local transcript replay; this setting is not a blanket claim about a provider's retention policy. Anthropic uses the versioned Messages contract `2023-06-01`. Gemini uses GenerateContent, not Interactions or Vertex AI authentication.

Gemini accepts attached base64 images here, not arbitrary remote image URLs. Messages supports attachments and HTTPS image URLs. Responses supports attached images and HTTPS image URLs. Select an image-capable model for visual tasks. These transports do not enable provider-hosted shell, computer or browsing tools: Companion remains responsible for tool execution and approval.

Reference API contracts: [Messages streaming](https://platform.claude.com/docs/en/build-with-claude/streaming), [Gemini GenerateContent](https://ai.google.dev/api/generate-content), and [Responses streaming](https://developers.openai.com/api/docs/guides/streaming-responses). These adapters are original implementations, not copied SDK code.

## Verification limits

The Dot route has a bounded live check. The native Ollama adapter has HTTP protocol tests covering discovery, text, thinking, tool-result replay, image conversion, capability rejection, interrupted streams and cancellation. Ollama and LM Studio are not installed on the development Mac, so these changes do not claim a live local-model quality benchmark. Other compatible hosted providers need their own credentials for live verification.

Messages, Gemini and Responses adapters have local HTTP fixture coverage for streamed text, reasoning/signature replay, tool calls/results, images, discovery, failure classification, interrupted streams and cancellation. No live paid requests were made for these three adapters. Their live model quality and account-specific compatibility remain unverified.

## Reasoning controls

In **Model connection**, use **Find models** to refresh the selected provider's catalog. The Reasoning control offers only levels explicitly listed by that model in `supported_reasoning_efforts` or `reasoning_efforts`. A generic `reasoning` capability alone does not establish which levels work.

The alpha applies these controls to Chat Completions endpoints. If the catalog declares the structured `reasoning` parameter, Companion sends `{ "reasoning": { "effort": "high" } }`; otherwise it uses the standard `reasoning_effort` parameter. Before generation, the selected level is checked again against the endpoint's catalog. Unsupported settings stop with an actionable error rather than falling back or silently changing the model.

**Provider default** sends no effort override. Native Messages, Gemini, Responses and Ollama remain on provider defaults in this alpha. Their streamed reasoning output is separate from selecting an effort level. No capabilities are inferred from a model's name. Changing the model or endpoint resets an uncarried preference to Default; saved connections retain an explicitly selected preference.

Ollama `/api/show` metadata is cached in memory for up to 60 seconds, with a 32-entry limit. Keys separate endpoint, protocol, credential and model. Concurrent checks share a read; failures are not cached. **Find models** invalidates that connection's metadata. The cache keeps capability names and context limits, not prompts, templates or generated responses. No model is downloaded or replaced automatically.

## Reported usage

Settings → General → Usage lists the latest 100 model requests, their completion status and elapsed time. Token counters appear only when the provider supplies them. A missing counter is unknown, not zero. Cached-token fields are preserved when supplied; provider accounting conventions differ. This is not a credit balance, cost estimate or invoice. Search, speech and other service charges are not included in this model-request view.
