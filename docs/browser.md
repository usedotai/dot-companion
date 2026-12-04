# Use the browser

Install Google Chrome, then enable Settings → Advanced → Isolated browser. Browser connection → Test starts and closes a temporary isolated profile. It does not open your personal profile or copy its cookies.

Companion keeps a separate persistent profile per conversation. Log in manually there only when needed. The agent can open pages, inspect text and controls, fill fields, click and capture a screenshot. Actions still pass through approvals.

If a site needs a login or human verification, the browser handoff brings its window forward. Complete the step yourself and resume the task from Activity. Companion does not solve CAPTCHAs or import another browser's session.

An unavailable browser reports missing dependencies or Chrome. A closed page can be reopened on the next action. Browser profiles remain in local state and may contain login sessions; treat them as secrets. The browser can reach local development servers, unlike public-page retrieval, so approve URLs carefully.
