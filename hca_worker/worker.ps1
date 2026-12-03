<#
HCA CV assessment worker (runs on the laptop, uses the local Claude Code login).

Flow per run:
  1. SSH to devastator, claim up to MaxPerRun jobs: <Volume>/hca_ai/queue/*.json -> processing/
  2. Download job JSON + CV files (base64 over SSH)
  3. claude -p with prompt.md + assessment.schema.json (Read tool only)
  4. Compute ai_score from the HCA weights, upload result -> hca_ai/results/<candidate>.json
     (Joget imports results into the candidate record; see joget/ folder)
  Failures -> hca_ai/results/<candidate>.json with status=failed, job moved to failed/

Run once:   powershell -ExecutionPolicy Bypass -File worker.ps1
Dry check:  powershell -ExecutionPolicy Bypass -File worker.ps1 -Check
#>
param([switch]$Check)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir 'worker.log'

function Write-Log([string]$msg) {
    $line = '{0}  {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
    Write-Host $line
}

function Expand-UserPath([string]$p) {
    if ($p -like '~*') { return (Join-Path $env:USERPROFILE $p.Substring(1).TrimStart('\', '/')) }
    return $p
}

$cfgPath = Join-Path $Root 'config.psd1'
if (-not (Test-Path $cfgPath)) { $cfgPath = Join-Path $Root 'config.example.psd1' }
$Cfg = Import-PowerShellDataFile $cfgPath
$SshKey = Expand-UserPath $Cfg.SshKey
$ClaudeExe = Expand-UserPath $Cfg.ClaudeExe
$Q = "$($Cfg.Volume)/hca_ai"
$Upload = "$($Cfg.Volume)/app_formuploads/candidate"

# ---------- process helpers ----------
function ConvertTo-CmdArg([string]$a) {
    # Quote one argument following CommandLineToArgvW rules
    if ($a -ne '' -and $a -notmatch '[\s"]') { return $a }
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('"')
    $bs = 0
    foreach ($ch in $a.ToCharArray()) {
        if ($ch -eq '\') { $bs++; continue }
        if ($ch -eq '"') { [void]$sb.Append('\' * ($bs * 2 + 1)); [void]$sb.Append('"'); $bs = 0; continue }
        if ($bs) { [void]$sb.Append('\' * $bs); $bs = 0 }
        [void]$sb.Append($ch)
    }
    if ($bs) { [void]$sb.Append('\' * ($bs * 2)) }
    [void]$sb.Append('"')
    return $sb.ToString()
}

function Invoke-Exe([string]$exe, [string[]]$argv, [string]$stdin = $null, [int]$timeoutSec = 120, [string]$cwd = $null) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $exe
    $psi.Arguments = ($argv | ForEach-Object { ConvertTo-CmdArg $_ }) -join ' '
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.RedirectStandardInput = $true
    $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
    $psi.CreateNoWindow = $true
    if ($cwd) { $psi.WorkingDirectory = $cwd }
    $p = [Diagnostics.Process]::Start($psi)
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    if ($stdin) {
        # write raw bytes: StreamWriter.Write would prepend a UTF-8 BOM in PS 5.1
        $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($stdin)
        $p.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $p.StandardInput.BaseStream.Flush()
    }
    # close the raw stream: StandardInput.Close() would flush a BOM preamble in PS 5.1
    $p.StandardInput.BaseStream.Close()
    if (-not $p.WaitForExit($timeoutSec * 1000)) {
        try { $p.Kill() } catch {}
        throw "$([IO.Path]::GetFileName($exe)) timed out after ${timeoutSec}s"
    }
    $p.WaitForExit()
    return [pscustomobject]@{ Code = $p.ExitCode; Out = $outTask.Result; Err = $errTask.Result }
}

function Invoke-Remote([string]$cmd, [string]$stdin = $null, [int]$timeoutSec = 120) {
    $argv = @('-i', $SshKey, '-p', "$($Cfg.SshPort)", '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=20',
        "$($Cfg.SshUser)@$($Cfg.SshHost)", $cmd)
    $r = Invoke-Exe $Cfg.SshExe $argv $stdin $timeoutSec
    if ($r.Code -ne 0) { throw "remote command failed ($($r.Code)): $(($r.Err -split "`n" | Where-Object { $_ -notmatch '^\*\*' }) -join ' ')" }
    return $r.Out
}

function Get-RemoteBytes([string]$path) {
    $b64 = Invoke-Remote "sudo base64 -w0 '$path'" -timeoutSec 180
    return [Convert]::FromBase64String($b64.Trim())
}

function Send-RemoteText([string]$path, [string]$text) {
    $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($text))
    $out = Invoke-Remote "set -o pipefail; tr -dc 'A-Za-z0-9+/=' | base64 -d | sudo tee '$path.tmp' >/dev/null && sudo test -s '$path.tmp' && sudo chown 1000:1000 '$path.tmp' && sudo mv '$path.tmp' '$path' && echo ok" $b64
    if ($out.Trim() -ne 'ok') { throw "upload of $path failed" }
}

function Test-SafeName([string]$s) { return ($s -and $s -notmatch "['/\\`$]" -and $s -notmatch '\.\.') }

# ---------- assessment ----------
function Get-AiScore($assessment, $weights) {
    $total = 0.0; $wsum = 0.0
    $map = @{}
    if ($weights) { $weights.PSObject.Properties | ForEach-Object { $map[$_.Name.ToLower()] = [double]$_.Value } }
    foreach ($c in $assessment.criteria) {
        $w = $map[[string]$c.group.ToLower()]
        if ($null -eq $w) { continue }
        $total += $w * [double]$c.score; $wsum += $w
    }
    if ($wsum -le 0) {
        $s = @($assessment.criteria | ForEach-Object { [double]$_.score })
        if (-not $s.Count) { return $null }
        return [int][Math]::Round(($s | Measure-Object -Average).Average)
    }
    return [int][Math]::Round($total / $wsum)
}

function Invoke-Assessment($job, [string]$workDir) {
    $system = Get-Content -LiteralPath (Join-Path $Root 'prompt.md') -Raw -Encoding UTF8
    $schema = (Get-Content -LiteralPath (Join-Path $Root 'assessment.schema.json') -Raw -Encoding UTF8 | ConvertFrom-Json | ConvertTo-Json -Depth 20 -Compress)
    $files = @(Get-ChildItem -LiteralPath $workDir -File | Where-Object { $_.Name -ne 'job.json' } | ForEach-Object { $_.Name })
    $prompt = "Assess this candidate. Read job.json" + $(if ($files.Count) { " and the CV file(s): " + ($files -join ', ') } else { '' }) + " in the current folder, then return the structured assessment."
    $argv = @('-p', $prompt, '--output-format', 'json', '--json-schema', $schema, '--model', $Cfg.Model,
        '--system-prompt', $system, '--allowedTools', 'Read',
        '--disallowedTools', 'Bash', 'Write', 'Edit', 'WebFetch', 'WebSearch', 'NotebookEdit', 'Task',
        '--no-session-persistence')
    $r = Invoke-Exe $ClaudeExe $argv $null ([int]$Cfg.ClaudeTimeoutSec) $workDir
    $raw = ($r.Out | Out-String).Trim()
    if (-not $raw) { throw "claude returned nothing (exit $($r.Code)): $($r.Err)" }
    $res = $raw | ConvertFrom-Json
    if ($res.is_error) { throw "claude error: $($res.result)" }
    $a = $res.structured_output
    if (-not $a) { $a = ($res.result | ConvertFrom-Json) }
    if (-not $a.criteria) { throw 'assessment missing criteria' }
    return [pscustomobject]@{ Assessment = $a; Usage = $res.usage; CostUsd = $res.total_cost_usd; DurationMs = $res.duration_ms }
}

# ---------- main ----------
if ($Check) {
    Write-Log "check: config=$cfgPath"
    Write-Log ("check: ssh -> " + (Invoke-Remote "hostname; sudo ls $Q").Trim().Replace("`n", ' '))
    try {
        Send-RemoteText "$Q/results/.selftest" ('{"selftest":"' + ('x' * 12000) + '"}')
        $sz = (Invoke-Remote "sudo stat -c %s '$Q/results/.selftest';sudo rm -f '$Q/results/.selftest'").Trim()
        Write-Log "check: upload round-trip -> $sz bytes"
    } catch { Write-Log "check: upload FAILED -> $($_.Exception.Message)" }
    $st = Invoke-Exe $ClaudeExe @('auth', 'status') $null 30
    Write-Log ("check: claude auth -> " + (($st.Out | ConvertFrom-Json).loggedIn))
    return
}

# single instance lock
$lockPath = Join-Path $LogDir 'worker.lock'
try { $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') } catch { return }

try {
    # requeue jobs stuck in processing > 30 min (laptop slept / crashed)
    Invoke-Remote "sudo find $Q/processing -name '*.json' -mmin +30 -exec mv -t $Q/queue {} + 2>/dev/null; true" | Out-Null

    $names = @((Invoke-Remote "sudo ls -1tr $Q/queue 2>/dev/null | grep '\.json$' | head -n $($Cfg.MaxPerRun); true") -split "`n" |
        ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if (-not $names.Count) { return }

    foreach ($name in $names) {
        if (-not (Test-SafeName $name)) { Write-Log "skip unsafe name: $name"; continue }
        $claimed = Invoke-Remote "sudo mv '$Q/queue/$name' '$Q/processing/$name' 2>/dev/null && echo ok; true"
        if ($claimed.Trim() -ne 'ok') { continue }   # someone else took it

        $cid = [IO.Path]::GetFileNameWithoutExtension($name)
        $workDir = Join-Path $env:TEMP "hca_ai\$cid"
        $started = Get-Date
        try {
            $jobText = [Text.Encoding]::UTF8.GetString((Get-RemoteBytes "$Q/processing/$name"))
            $job = $jobText | ConvertFrom-Json
            if ($job.candidate_id) { $cid = [string]$job.candidate_id }
            if (-not (Test-SafeName $cid)) { throw "unsafe candidate_id" }
            Write-Log "job $cid ($($job.candidate.full_name)) start"

            if (Test-Path $workDir) { Remove-Item -Recurse -Force $workDir }
            New-Item -ItemType Directory -Force -Path $workDir | Out-Null
            $job | Add-Member -NotePropertyName lang -NotePropertyValue $Cfg.Lang -Force
            [IO.File]::WriteAllText((Join-Path $workDir 'job.json'), ($job | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))

            foreach ($f in @($job.cv_files)) {
                if (-not $f) { continue }
                $fn = [string]$f
                if (-not (Test-SafeName $fn)) { Write-Log "  skip unsafe file name"; continue }
                if ($fn -notmatch '\.(pdf|png|jpe?g)$') { continue }  # docx: Joget cv_text is used instead
                $bytes = Get-RemoteBytes "$Upload/$cid/$fn"
                if ($bytes.Length -gt 15MB) { Write-Log "  skip large file $fn"; continue }
                [IO.File]::WriteAllBytes((Join-Path $workDir $fn), $bytes)
            }

            $out = Invoke-Assessment $job $workDir
            $score = Get-AiScore $out.Assessment $job.standard.weights
            $result = [ordered]@{
                candidate_id = $cid
                job_id       = $job.job_id
                jr_id        = $job.job_requirement.id
                status       = 'done'
                scored_at    = (Get-Date -Format 'yyyy-MM-dd HH:mm')
                model        = $Cfg.Model
                ai_score     = $score
                threshold    = $job.standard.threshold
                assessment   = $out.Assessment
                duration_s   = [int]((Get-Date) - $started).TotalSeconds
            }
            Send-RemoteText "$Q/results/$cid.json" ($result | ConvertTo-Json -Depth 20)
            Invoke-Remote "sudo rm -f '$Q/processing/$name'" | Out-Null
            Write-Log "job $cid done: score=$score rec=$($out.Assessment.recommendation) in $($result.duration_s)s"
        }
        catch {
            $msg = $_.Exception.Message
            Write-Log "job $cid FAILED: $msg"
            try {
                $fail = [ordered]@{ candidate_id = $cid; status = 'failed'; scored_at = (Get-Date -Format 'yyyy-MM-dd HH:mm'); error = $msg }
                Send-RemoteText "$Q/results/$cid.json" ($fail | ConvertTo-Json)
                Invoke-Remote "sudo mv '$Q/processing/$name' '$Q/failed/$name' 2>/dev/null; true" | Out-Null
            } catch { Write-Log "  could not report failure: $($_.Exception.Message)" }
        }
        finally {
            if (Test-Path $workDir) { Remove-Item -Recurse -Force $workDir -ErrorAction SilentlyContinue }
        }
    }
}
finally {
    $lock.Close()
}
