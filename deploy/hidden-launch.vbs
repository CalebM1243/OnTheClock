' Runs a command with no visible window and waits for it, passing on its exit code.
' Scheduled tasks start it as: wscript.exe //B //Nologo hidden-launch.vbs <program> <args...>
' wscript.exe is a Windows-subsystem program, so unlike powershell.exe or cmd.exe it never
' opens (or flashes) a console window, and window style 0 hides the program it starts.
' //B hides every error dialog, so a launch that fails is appended to
' data\logs\hidden-launch.log (or the file named by HIDDEN_LAUNCH_LOG) and exits 1.
Option Explicit
Dim shell, fso, i, arg, line, code, logPath, stream, message
If WScript.Arguments.Count < 1 Then WScript.Quit 2
line = ""
For i = 0 To WScript.Arguments.Count - 1
    arg = WScript.Arguments(i)
    If Len(arg) = 0 Or InStr(arg, " ") > 0 Or InStr(arg, vbTab) > 0 Then arg = Chr(34) & arg & Chr(34)
    If i > 0 Then line = line & " "
    line = line & arg
Next
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
On Error Resume Next
code = shell.Run(line, 0, True)
If Err.Number <> 0 Then
    logPath = shell.ExpandEnvironmentStrings("%HIDDEN_LAUNCH_LOG%")
    If logPath = "%HIDDEN_LAUNCH_LOG%" Or Len(logPath) = 0 Then
        logPath = fso.BuildPath(fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName)), "data\logs\hidden-launch.log")
    End If
    message = Now & " could not start: " & line & " (error " & Err.Number & ": " & Err.Description & ")"
    Err.Clear
    fso.CreateFolder fso.GetParentFolderName(logPath)
    Err.Clear
    Set stream = fso.OpenTextFile(logPath, 8, True)
    stream.WriteLine message
    stream.Close
    WScript.Quit 1
End If
WScript.Quit code
