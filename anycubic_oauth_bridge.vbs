' Silent Windows URI bridge for acnext:// and acnextcn:// OAuth callbacks.
' 1. When OrcaSlicer's Anycubic plugin is actively waiting on 127.0.0.1:18923,
'    delivers acnext://login?code=... straight to OrcaSlicer (without launching AnycubicSlicerNext).
' 2. Otherwise forwards the URI transparently to any previously installed AnycubicSlicerNext handler.

Option Explicit

If WScript.Arguments.Count < 1 Then WScript.Quit 0

Dim rawUrl, lowUrl, scheme, sepPos
rawUrl = Trim(WScript.Arguments(0))
lowUrl = LCase(rawUrl)
sepPos = InStr(lowUrl, "://")
If sepPos <= 1 Then WScript.Quit 0
scheme = Left(lowUrl, sepPos - 1)

' Only intercept login callbacks when OrcaSlicer's local listener is actively waiting.
If InStr(1, lowUrl, "://login", 1) > 0 Then
    Dim delivered
    delivered = TryDeliverToOrca(rawUrl)
    If delivered Then WScript.Quit 0
End If

' Fallback: forward to AnycubicSlicerNext (or previous HKCU handler if backed up).
ForwardToOriginalHandler scheme, rawUrl
WScript.Quit 0

Function TryDeliverToOrca(urlStr)
    On Error Resume Next
    Dim http
    Set http = CreateObject("WinHttp.WinHttpRequest.5.1")
    http.SetTimeouts 600, 600, 1500, 1500
    http.Open "POST", "http://127.0.0.1:18923/callback", False
    http.SetRequestHeader "Content-Type", "text/plain; charset=utf-8"
    http.Send urlStr
    If Err.Number = 0 And http.Status = 200 Then
        TryDeliverToOrca = True
    Else
        TryDeliverToOrca = False
    End If
    Err.Clear
End Function

Sub ForwardToOriginalHandler(schemeName, urlStr)
    On Error Resume Next
    Dim sh, cmd, key1, key2
    Set sh = CreateObject("WScript.Shell")

    key1 = "HKCU\Software\AnycubicOrcaPlugin\PrevHandler_" & schemeName
    cmd = ""
    cmd = sh.RegRead(key1)
    Err.Clear

    If cmd = "" Then
        key2 = "HKLM\Software\Classes\" & schemeName & "\shell\open\command\"
        cmd = sh.RegRead(key2)
        Err.Clear
    End If

    If cmd <> "" And InStr(1, LCase(cmd), "anycubic_oauth_bridge.vbs", 1) = 0 Then
        Dim finalCmd
        If InStr(cmd, "%1") > 0 Then
            finalCmd = Replace(cmd, "%1", urlStr)
        Else
            finalCmd = cmd & " """ & urlStr & """"
        End If
        sh.Run finalCmd, 1, False
    End If
End Sub
