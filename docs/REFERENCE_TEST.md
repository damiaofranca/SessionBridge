# Reference test (manual)

Reproduces the procedure validated on Ubuntu, end to end, with a real Claude Desktop.
Run it on each operating system before a release. Automated tests cannot open the
Desktop UI, so this is the check behind the "it appears and opens" criterion.

Prerequisites: two accounts (A = source, B = destination) that have each signed in to
Claude Desktop on this computer at least once, and a Claude Code conversation in A.

1. Quit Claude Desktop completely (tray / menu-bar icon included).
2. `sessionbridge scan`: both accounts and their organizations are listed.
3. `sessionbridge list <A>`: the conversation is listed with History = yes.
4. `sessionbridge backup <A> --with-history` and `sessionbridge backup <B>`.
5. `sessionbridge plan --from <A> --to <B> <id>`: no blocking issue.
6. `sessionbridge migrate --from <A> --to <B> <id>`, answer yes. Note the transfer id.
7. `sessionbridge verify <transfer>`: no FAIL; "original intact".
8. Open Claude Desktop signed in to B. The conversation is in the sidebar and opens with its
   full history.
9. Sign in to A. The conversation is still there and opens.
10. Quit Desktop, `sessionbridge confirm <transfer>`; `sessionbridge log` shows `completed`.
11. Undo check: run a second transfer of another conversation, then `sessionbridge undo <id>`
    (use `--force` if Desktop has opened it since) and check it disappears from B only.

Between computers: `export` on computer 1, copy the zip, `import` on computer 2, then steps 7-10.
Record OS, Claude Desktop version and result in the release notes.
