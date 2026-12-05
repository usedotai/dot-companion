# Use the browser

Install Google Chrome and the browser extra, then enable **Settings → Advanced → Isolated browser**. Connection → Test starts and closes a temporary isolated profile. It does not open your personal profile or copy its cookies.

Each conversation has its own persistent browser profile. Log in there yourself when needed. Profiles can contain signed-in sessions, so protect the local state folder.

## Work with a page

Ask normally:

> Open the local demo at http://localhost:3000, try its color selector, and check the result.

The browser tool can open pages, inspect text and controls, capture screenshots, click, fill fields, press keys, select options, hover, scroll and drag between observed controls. It can list, create, select and close its own tabs. Popups appear in that same tab list. A popup whose first request starts before its frame exists is blocked conservatively. Its URL is reported so the agent can open that page explicitly; submitted forms must not be blindly replayed. Waits are bounded to five seconds per action.

Inspection returns an `observation_id` and control references. Input requires the current observation from the same task and tab. A successful input returns a new observation. References expire after two minutes, after another observation or input, and when navigation changes the page. A changed or detached target requires another inspection. Exact role/name targeting is supported; a CSS selector must resolve to one of the observed controls.

Approval remains required. These references reduce stale targeting mistakes; they do not prove that a page is trustworthy or that an action succeeded. The agent must inspect the result.

## Take over

For login or human verification, handoff brings the browser forward and pauses the task. While you control it, no task in that conversation can send browser input. Inspection remains available. Complete the step and use **Resume** on the task that requested handoff. The lock persists across a Companion restart. Explicitly resuming or stopping its owning task releases it.

Companion does not solve CAPTCHAs or import personal browser sessions. Stop the owning task if you want to abandon a handoff. A different task cannot release it.

## Local sites and network policy

Public HTTP and HTTPS destinations are allowed. Private network destinations, cloud metadata, embedded URL credentials and ambiguous URL syntax are rejected. Requests and redirect targets are checked. Service workers are disabled, and supported Playwright versions also apply the policy to WebSockets.

A localhost demo requires an approved `open` or `new_tab` request with `allow_local=true`. This grants only that exact scheme, hostname and port within the conversation's running browser session. It does not open the rest of the LAN or other local ports. A restart requires approving the local origin again.

This policy is defense in depth, not network isolation. Browser DNS resolution is not pinned to the checked address, so DNS rebinding is not fully prevented. Use a separate machine or network sandbox for hostile sites.

## Limits

The alpha does not expose file upload, download management, JavaScript evaluation or dialog controls to the agent. Inspection includes up to 250 controls from the main page and 16,000 text characters; cross-origin frames require further work. Drag support is pointer-based and does not guarantee every site's custom drag implementation. Missing Chrome or browser dependencies produce a setup error.

Real Chrome fixtures cover element references, changed targets, role/name targeting, selectors, tab ownership, popups, navigation redirects, local-origin boundaries, drag input, scrolling and handoff ownership. They do not establish compatibility with every website.
