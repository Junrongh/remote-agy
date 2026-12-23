# Invoke an existing AGY sidebar hyperlink by exact ID, without typing or sending messages.
param(
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F-]{36}$')][string]$Conversation,
    [Parameter(Mandatory)][ValidateSet('local','remote')][string]$Side,
    [Parameter(Mandatory)][int]$Port
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$element = [System.Windows.Automation.AutomationElement]
$tree = [System.Windows.Automation.TreeScope]
$control = [System.Windows.Automation.ControlType]
$rootFilter = [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, $control::Document)
$linkFilter = [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, $control::Hyperlink)
$origin = [regex]::Escape("http://127.0.0.1:$Port/")
$prefix = if ($Side -eq 'remote') { 'rc~[a-zA-Z0-9_.:-]+~' } else { '' }
$pattern = "^" + $origin + "c/$prefix$Conversation(?:[?#].*)?$"

function Get-AgyAddress($Node) {
    $value = $Node.GetCurrentPropertyValue([System.Windows.Automation.ValuePattern]::ValueProperty)
    if ($value -is [string]) { return $value }
    return ''
}

$windows = @()
foreach ($process in Get-Process -Name Antigravity -ErrorAction SilentlyContinue) {
    if ($process.MainWindowHandle -eq [IntPtr]::Zero -or $process.Path -notlike '*\antigravity\Antigravity.exe') { continue }
    $filter = [System.Windows.Automation.PropertyCondition]::new($element::ProcessIdProperty, $process.Id)
    foreach ($window in $element::RootElement.FindAll($tree::Children,$filter)) {
        foreach ($doc in $window.FindAll($tree::Descendants,$rootFilter)) {
            if ((Get-AgyAddress $doc) -match "^$origin") { $windows += $doc }
        }
    }
}
if ($windows.Count -ne 1) { exit 2 }
$doc = $windows[0]
if ((Get-AgyAddress $doc) -match $pattern) { exit 0 }
$targets = @()
foreach ($entry in $doc.FindAll($tree::Descendants,$linkFilter)) {
    if ((Get-AgyAddress $entry) -match $pattern) { $targets += $entry }
}
if ($targets.Count -ne 1) { exit 3 }
$invoke = $targets[0].GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
if ((Get-AgyAddress $targets[0]) -notmatch $pattern) { exit 4 }
$invoke.Invoke()
for ($i=0; $i -lt 15; $i++) {
    Start-Sleep -Milliseconds 100
    if ((Get-AgyAddress $doc) -match $pattern) { exit 0 }
}
exit 5
