' Runs a command with no visible window and waits for it, passing on its exit code.
' Scheduled tasks start it as: wscript.exe //B //Nologo hidden-launch.vbs <program> <args...>
' wscript.exe is a Windows-subsystem program, so unlike powershell.exe or cmd.exe it never
' opens (or flashes) a console window, and window style 0 hides the program it starts.
Option Explicit
Dim shell, i, arg, line, code
If WScript.Arguments.Count < 1 Then WScript.Quit 2
line = ""
For i = 0 To WScript.Arguments.Count - 1
    arg = WScript.Arguments(i)
    If Len(arg) = 0 Or InStr(arg, " ") > 0 Or InStr(arg, vbTab) > 0 Then arg = Chr(34) & arg & Chr(34)
    If i > 0 Then line = line & " "
    line = line & arg
Next
Set shell = CreateObject("WScript.Shell")
code = shell.Run(line, 0, True)
WScript.Quit code
