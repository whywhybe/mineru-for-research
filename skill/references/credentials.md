# Credentials and reminders

## Choose the execution context

1. Reuse completed local results and run library commands offline. Never fetch the Token to diagnose an offline operation.
2. For a remote operation, a nonempty `MINERU_API_TOKEN` in the process takes precedence. If the API rejects that source, check the environment or secret manager. Replacing a DPAPI file will have no effect while the override remains active. Never print the value.
3. With Windows DPAPI, a Codex sandbox can see another profile or see the encrypted file without being able to decrypt it. From the first credentialed operation, request the host's normal approval for the **entire reader command** in the Windows account that configured the credential. Use the same account and an explicit original `--cache-root` for later queries. Codex can use `sandbox_permissions: "require_escalated"` for this operation. Approval alone cannot establish the Windows identity. Python never elevates itself.
4. If `LOCAL_CREDENTIAL_CONTEXT` occurs, follow [the saved state](resume.md) in that approved context once. If approval is denied or access still fails, stop, keep the cache ID and report the category and step. Never move the decrypted credential across contexts, weaken DPAPI protection or run `scripts/read-token.ps1` directly. Its stdout is a private pipe to Python.

The reader checks the effective Windows account against known dedicated Codex sandbox names before inspecting the DPAPI file. Inherited environment values alone cannot identify the user. Other restricted environments may still report a missing file, access error or decryption failure. Verify the account and user profile before reconfiguring anything.

## Token replacement and one-shot reminder

Never check expiry before parsing or on a daily schedule. Do not probe the API to test Token validity. Only an actual API authentication rejection triggers a replacement notice; other failures retain their own diagnosis. Existing cached results need no token.

When configuring/replacing a Token, provide the local PowerShell command for scripts/configure-token.ps1; never request the secret in chat. Ask for the actual expiry date if unknown; do not infer it from credential-file timestamps. The configuration script prepares a secret-free reminder-request.json under LOCALAPPDATA/CodexMinerU. It does not schedule a task.

After the user confirms configuration, proactively discover Codex automation_update and its list/read tools. Create a reminder only when the current user has authorized it; preserve existing authorization across replacements. The bundled request defaults to 09:00 Asia/Shanghai on the calendar day before expiry; confirm or adapt that time if the user wants a different schedule. Use the tool's supported one-shot scheduling schema, never an invented directive or daily polling. Update the previously recorded automation ID instead of duplicating it. Save the returned ID and scheduled date in token-metadata.json only after success. On replacement, reschedule the same reminder for the new expiry. If one-shot scheduling or the tool is unavailable, state that the reminder remains pending and provide the prepared date/prompt; do not edit Codex internal databases or claim it is scheduled. Do not silently substitute Windows Task Scheduler.

The reminder only tells the user to create a replacement on MinerU and run the PowerShell configuration command. It must not call MinerU, decrypt the token, or inspect validity. Include the actual date in the task and retire the reminder after one notification. Read metadata only for token setup/reminder management, never in the paper ingestion path.
