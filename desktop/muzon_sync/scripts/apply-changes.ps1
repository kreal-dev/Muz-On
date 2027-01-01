# Applies the phone's changes in iTunes on Windows, for Muz On Sync (the twin of tools/apply-changes.js).
#   -Changes <library-changes.json> -State <made-playlists.txt>   playlists made or changed on the phone
#   -Songs <file with one path per line>                          adds songs to the library
# Prints one line for each playlist done: "<own id> <iTunes id> <rev>" or "<iTunes id> <rev>".
# Hearts cannot be set: the COM interface of iTunes has no such property.
param([string]$Changes = "", [string]$State = "", [string]$Songs = "")
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
function Note([string]$text) { [Console]::Error.WriteLine($text) }

$itunes = New-Object -ComObject iTunes.Application
$library = $itunes.LibraryPlaylist

if ($Songs) {
    Get-Content $Songs -Encoding UTF8 | Where-Object { $_ } | ForEach-Object { [void]$library.AddFile($_) }
}
if (-not $Changes) { exit 0 }

function Pid-Of($obj) { "{0:X8}{1:X8}" -f $itunes.ITObjectPersistentIDHigh($obj), $itunes.ITObjectPersistentIDLow($obj) }
function Split-Pid([string]$id) { [Convert]::ToInt32($id.Substring(0, 8), 16), [Convert]::ToInt32($id.Substring(8, 8), 16) }
function Track-Of([string]$id) { if ($id -notmatch '^[0-9A-Fa-f]{16}$') { return $null }; $h, $l = Split-Pid $id; $library.Tracks.ItemByPersistentID($h, $l) }
function Playlist-Of([string]$id) { $h, $l = Split-Pid $id; $itunes.LibrarySource.Playlists.ItemByPersistentID($h, $l) }
function Ids-Of($playlist) { $out = @(); for ($i = 1; $i -le $playlist.Tracks.Count; $i++) { $out += Pid-Of $playlist.Tracks.Item($i) }; ,$out }

# Brings the playlist's songs to $wanted with as little work as it can.
function Set-Tracks($playlist, [string[]]$wanted) {
    $wanted = @($wanted | Where-Object { $_ -and (Track-Of $_) } | ForEach-Object { $_.ToUpper() })
    $now = Ids-Of $playlist
    if (($now -join ",") -eq ($wanted -join ",")) { return }
    $kept = @($now | Where-Object { $wanted -contains $_ })
    $prefix = $now.Count -le $wanted.Count
    for ($i = 0; $prefix -and $i -lt $now.Count; $i++) { if ($wanted[$i] -ne $now[$i]) { $prefix = $false } }
    if ($prefix) {
        $wanted | Select-Object -Skip $now.Count | ForEach-Object { [void]$playlist.AddTrack((Track-Of $_)) }
    } elseif (($kept -join ",") -eq ($wanted -join ",")) {
        for ($i = $now.Count; $i -ge 1; $i--) { if ($wanted -notcontains $now[$i - 1]) { $playlist.Tracks.Item($i).Delete() } }
    } else {
        for ($i = $playlist.Tracks.Count; $i -ge 1; $i--) { $playlist.Tracks.Item($i).Delete() }
        $wanted | ForEach-Object { [void]$playlist.AddTrack((Track-Of $_)) }
    }
}

$made = @{}
if (Test-Path $State) { Get-Content $State -Encoding UTF8 | ForEach-Object { $p = $_.Trim().Split(" "); if ($p.Count -eq 2) { $made[$p[0]] = $p[1] } } }
$todo = Get-Content $Changes -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($c in @($todo.playlists)) {
    if (-not $c) { continue }
    try {
        if ($c.new) {
            $pl = $null
            if ($made[$c.id]) { $pl = Playlist-Of $made[$c.id] }
            if (-not $pl) {
                $pl = $itunes.CreatePlaylist($c.name)
                $made[$c.id] = Pid-Of $pl
                New-Item -ItemType Directory -Force (Split-Path $State) | Out-Null
                [IO.File]::WriteAllLines($State, [string[]]@($made.GetEnumerator() | ForEach-Object { "$($_.Key) $($_.Value)" }))
            } elseif ($pl.Name -ne $c.name) { $pl.Name = $c.name }
            Set-Tracks $pl @($c.tracks)
            Write-Output "$($c.id) $($made[$c.id]) $($c.rev)"
            continue
        }
        $pl = Playlist-Of $c.id
        if (-not $pl) { Note "no playlist $($c.id)"; continue }
        if ($pl.Smart) { Note "smart, left to its rules: $($pl.Name)"; continue }
        if ($c.deleted) { $pl.Delete() }
        else {
            if ($c.name -and $pl.Name -ne $c.name) { $pl.Name = $c.name }
            if ($null -ne $c.tracks) { Set-Tracks $pl @($c.tracks) }
        }
        Write-Output "$($c.id) $($c.rev)"
    } catch { Note "cannot apply $($c.id): $_" }
}
