#Requires AutoHotkey v2.0

^e::
{
    NumPhotos := 53
    Title := "5 Room Resale"
    Description := "412 Serangoon Central"

    Loop NumPhotos
    {
        Click 2640, 1117 ; Select title textbox
        Send("^a")         ; Ctrl + A (Select All)
        Sleep(300)         ; Short delay to ensure selection
        Send("{Backspace}") ; Delete selected text
        SendText(Title)
        Sleep(500)
        
        Click 2634, 1287 ; Select description textbox
        Send("^a")         ; Ctrl + A (Select All)
        Sleep(300)         ; Short delay to ensure selection
        Send("{Backspace}") ; Delete selected text
        SendText(Description)
        Sleep(500)
        
        Click 2819, 723 ; Click 'next' arrow
        Sleep(500)
    }
    return
}

f12::exitapp