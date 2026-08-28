# Security note for the selected launch mode

The default launchers intentionally use:

```text
codex --dangerously-bypass-approvals-and-sandbox
```

That mode removes both command approval and Codex sandbox enforcement. Use it only inside an external containment boundary: a disposable VM/container, a dedicated unprivileged operating-system account, a project-only filesystem mount, and credentials with the minimum required scope. Keep SSH keys, browser profiles, cloud credentials, and unrelated documents outside that environment.

The repository's worker directories, hashes, manifests, and audits prevent accidental workflow drift; they are not a defense against a malicious or fully compromised process with unrestricted filesystem access.
