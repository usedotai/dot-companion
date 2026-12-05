# Voice

Speak a task or listen to a reply using a speech provider you choose. Voice is optional and disabled by default. It uses separate transcription and speech models, so a text model does not need to understand audio.

## Configure a provider

Set these fields in Connections, or through the authenticated settings API:

| Setting | Purpose |
| --- | --- |
| `voice_enabled` | Explicitly enable speech requests |
| `voice_url` | Compatible API base URL, including `/v1` where required |
| `voice_api_key` | Credential for that exact voice endpoint |
| `transcription_model` | Model accepting `POST /audio/transcriptions` |
| `voice_model` | Model accepting `POST /audio/speech` |
| `voice_name` | Provider-supported voice identifier |

A compatible transcription endpoint accepts multipart audio, `model` and `response_format=json`, then returns a JSON object with `text`. Speech accepts `model`, `input`, `voice` and `response_format=mp3`, then returns MP3 audio. Native provider APIs with a different protocol need an adapter. Model names alone do not prove compatibility.

If the voice URL exactly matches the configured inference URL, Companion may reuse the saved inference key. A different endpoint needs its own credential. Remote endpoints require HTTPS. Localhost may use HTTP for a local speech server. Redirects are rejected, so credentials do not follow a redirected request.

## Dictation

The browser requests microphone access only when you start recording. Audio goes to the local Companion server, which authenticates the provider request. Provider credentials never enter the browser recorder.

Transcription accepts Ogg, WebM, WAV, MP3, MP4 and FLAC up to 20 MB. The provider may support fewer formats or a smaller limit. Review the transcript before sending if your task has consequences.

This is bounded record-and-transcribe dictation. It is not a continuous realtime conversation, streaming transcription, speaker identification or background-noise cancellation. Provider quality determines transcription accuracy.

## Telegram voice messages

Pair a private Telegram chat first, then send a voice message shorter than two minutes and 20 MB. Companion transcribes it and submits the words as a normal task in that chat. A transcript beginning with `/` stays task text; it cannot execute bot commands. Existing computer, file and account approvals still apply.

Use `/voice on` for spoken replies and `/voice off` for text. Speech replies arrive as native MP3 attachments. Long prose uses message pages; long code remains a downloadable Markdown document. If speech generation fails before delivery, the text reply includes a short explanation. A Telegram delivery with an uncertain result is not automatically replayed.

## Privacy and costs

Audio is sent to the configured speech provider. On Telegram, Telegram also handles the original voice message and reply audio. Choosing a local speech endpoint keeps provider inference local but does not make Telegram a local service.

The transport keeps audio in bounded memory. Telegram transcripts become ordinary conversation history. A transcript can also be held in local recovery state until task submission succeeds. The existing state directory and secret-storage protections apply.

Speech requests may consume provider credits. Opening settings or viewing status does not issue a paid request. Requests are bounded to 60 seconds with two concurrent speech operations, and uncertain requests are not retried automatically.

## Validation

Local HTTP fixtures cover multipart transcription, native MP3 response handling, separate credentials, disabled state, response limits, cancellation and sanitized errors. Telegram fixtures cover paired-user restrictions, replay protection, voice preferences and native attachment delivery. These are protocol tests, not evidence that every provider or microphone works. Verify the provider and device you intend to use before relying on voice remotely.
