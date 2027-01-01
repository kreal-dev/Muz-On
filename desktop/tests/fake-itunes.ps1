# Stands for iTunes on Windows: the parts of its COM interface that apply-changes.ps1 uses.
#   fake-itunes.ps1 <apply-changes.ps1> <changes> <state>
# Starts with songs A, B, C (ids AAAA..., BBBB..., CCCC...), the playlist Mix (A, B) and a smart one.
param($Script, $Changes, $State)
class Song { [string]$Id; $List
    [void] Delete() { [void]$this.List.Songs.Remove($this) } }
class Songs { $List; $Library
    Songs($list) { $this.List = $list; $this | Add-Member ScriptProperty Count { $this.List.Songs.Count } }
    [object] Item([int]$n) { return $this.List.Songs[$n - 1] }
    [object] ItemByPersistentID([int]$h, [int]$l) { $id = "{0:X8}{1:X8}" -f $h, $l; foreach ($s in $this.List.Songs) { if ($s.Id -eq $id) { return $s } }; return $null } }
class List { [string]$Id; [string]$Name; [bool]$Smart; $All; $Tracks; $Songs = [System.Collections.ArrayList]::new()
    List($id, $name, $all) { $this.Id = $id; $this.Name = $name; $this.All = $all; $this.Tracks = [Songs]::new($this) }
    [object] AddTrack($song) { $s = [Song]::new(); $s.Id = $song.Id; $s.List = $this; [void]$this.Songs.Add($s); return $s }
    [void] Delete() { [void]$this.All.Remove($this) } }
class Lists { $All = [System.Collections.ArrayList]::new()
    [object] ItemByPersistentID([int]$h, [int]$l) { $id = "{0:X8}{1:X8}" -f $h, $l; foreach ($l2 in $this.All) { if ($l2.Id -eq $id) { return $l2 } }; return $null } }
class App { $LibraryPlaylist; $LibrarySource
    [int] ITObjectPersistentIDHigh($o) { return [Convert]::ToInt32($o.Id.Substring(0, 8), 16) }
    [int] ITObjectPersistentIDLow($o) { return [Convert]::ToInt32($o.Id.Substring(8, 8), 16) }
    [object] CreatePlaylist([string]$name) { $l = [List]::new("FEDCBA9876543210", $name, $this.LibrarySource.Playlists.All); [void]$l.All.Add($l); return $l } }

$lists = [Lists]::new()
$app = [App]::new()
$app.LibrarySource = [pscustomobject]@{ Playlists = $lists }
$app.LibraryPlaylist = [List]::new("0000000000000001", "Library", $lists.All)
foreach ($c in "A", "B", "C") { $s = [Song]::new(); $s.Id = $c * 16; [void]$app.LibraryPlaylist.AddTrack($s) }
$mix = [List]::new("D" * 16, "Mix", $lists.All); [void]$lists.All.Add($mix)
"A", "B" | ForEach-Object { [void]$mix.AddTrack([pscustomobject]@{ Id = $_ * 16 }) }
$clever = [List]::new("E" * 16, "Smart", $lists.All); $clever.Smart = $true; [void]$lists.All.Add($clever)
$old = [List]::new("9" * 16, "Old", $lists.All); [void]$lists.All.Add($old)

function New-Object { param($TypeName, $ComObject, [Parameter(ValueFromRemainingArguments)]$Rest)
    if ($ComObject) { return $app }
    Microsoft.PowerShell.Utility\New-Object $TypeName $Rest }
& $Script -Changes $Changes -State $State
$lists.All | ForEach-Object { "LIST $($_.Name) " + (($_.Songs | ForEach-Object { $_.Id[0] }) -join "") }
