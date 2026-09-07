Option Explicit

Const MinimumFreeVirtualKilobytes = 8388608

Dim service, systems, system, processes, process, freeVirtualKilobytes
Set service = GetObject("winmgmts:\\.\root\cimv2")
Set systems = service.ExecQuery("SELECT FreeVirtualMemory FROM Win32_OperatingSystem")

freeVirtualKilobytes = 0
For Each system In systems
    freeVirtualKilobytes = CLng(system.FreeVirtualMemory)
Next

If freeVirtualKilobytes < MinimumFreeVirtualKilobytes Then
    WScript.Echo Now & " waiting: only " & Round(freeVirtualKilobytes / 1024, 0) & " MB virtual memory is available"
    WScript.Quit 2
End If

Set processes = service.ExecQuery("SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name = 'python.exe'")
For Each process In processes
    If Not IsNull(process.CommandLine) Then
        If InStr(1, process.CommandLine, "train.py", vbTextCompare) > 0 And InStr(1, process.CommandLine, "--device 0", vbTextCompare) > 0 Then
            WScript.Echo Now & " waiting: GPU training is active in PID " & process.ProcessId
            WScript.Quit 3
        End If
    End If
Next

WScript.Echo Now & " capacity check passed with " & Round(freeVirtualKilobytes / 1024, 0) & " MB virtual memory available"
WScript.Quit 0
