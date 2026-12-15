Checkpoint ID: 01M9XN0J5XN6Q14XMSC0ASH4S8
Topic: why restart_proof.ps1 checks exit codes (commit "Fix restart_proof.ps1: don't abort on Cognee stderr logs")

What was tried: restart_proof.ps1 runs forget, then load, lets the process exit, and then asks in brand-new processes to prove the memory survives on disk.
What went wrong: the script died at its first command. Cognee writes log lines to stderr, and Windows PowerShell 5.1 turns native-command stderr into a terminating error when ErrorActionPreference is Stop.
What was learned: stderr output from a native program is not a reliable failure signal in PowerShell 5.1; the exit code is.
What changed: the script now uses ErrorActionPreference Continue and a Run helper that discards stderr and fails only when the exit code is non-zero. The real run then passed: after forget and load, two fresh processes answered HOLD (with a review ticket) for buyer Malee with a card reading Somsri, and ALLOW for buyer Malee with a card reading Malee, both from Cognee's on-disk storage.
Also changed in this checkpoint: .env.example now lists the Anthropic LLM and local fastembed variable names (placeholders only), and the README records the real results.
