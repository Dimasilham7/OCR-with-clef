@{
    # SSH to devastator (Joget host)
    SshExe      = 'C:\Windows\System32\OpenSSH\ssh.exe'
    SshHost     = '46.250.239.101'
    SshPort     = 2233
    SshUser     = 'beng'
    SshKey      = '~\.ssh\devastator_hca'

    # Joget wflow volume on the host (queue lives in <Volume>/hca_ai)
    Volume      = '/var/lib/docker/volumes/jogetdx8_joget-wflow/_data'

    # Claude Code CLI (log in once with: claude auth login)
    ClaudeExe   = '~\.local\bin\claude.exe'
    Model       = 'sonnet'
    Lang        = 'id'

    # Max CVs per run (Scheduled Task runs every minute)
    MaxPerRun   = 3
    ClaudeTimeoutSec = 300
}
